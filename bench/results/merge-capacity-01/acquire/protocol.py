"""Held-out BI11 crossover using the frozen 454 frame protocol. No live engine or file access on import."""

from collections import Counter, defaultdict
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path
import re
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
PANELS = ("active", "bypass", "heldout")
CAPACITIES = (162, 163, 164)
ARMS = ("OO", "FO")
BLOCKS = 16
HYPOTHESES = {"164/162": "higher", "162": "lower", "164": "higher"}
POLICY = dict(O="off", F="fence")
CACHE = "TRIPLELIGHT_TRACE_BLOCK_CACHE"
CASES = ("types4", "feature7", "types3", "feature3")
REQUESTS = dict(types4="730a458395c415141c9fc0410ede1abd10d2c9998a7b140c3101116259d7492a",
                feature7="a4a36793eb15890bf3e74d7819b9f553f6c364acf82beb07aa6d4bd568e71c80",
                feature3="b967637c0301a3d4b3add0ece99fec975287a7e8471d0b04819ef82e931ab6ab",
                types3="b9fae9759ff6d314e08392bcf81df263777cf2a90fd40c5ab6c878d1aeb12bb9")
LIMITS = dict(timeout=10, grace=3, startup_timeout=30, memory_mb=1024,
              max_rows=128, max_bytes=65536, expected_triples=101277080)
BASE_ENV = dict(PATH="/usr/bin:/bin", LC_ALL="C", LANG="C", TZ="UTC", RAYON_NUM_THREADS="1")
TRACE = "TRIPLELIGHT_TRACE_MERGE_SIP"
COUNTRIES = "US GB DE FR JP CA AU NL SE CH".split()
FIELDS = ["country", "products", "makers"]


def check(test, message):
    if not test:
        raise ValueError(message)


def sha(data):
    return sha256(data).hexdigest()


def file_hash(path):
    with path.open("rb") as f:
        h = sha256()
        while data := f.read(1 << 20):
            h.update(data)
    return h.hexdigest()


def wire(obj):
    return (json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False)+"\n").encode()


def unique(pairs):
    result = dict(pairs)
    check(len(result) == len(pairs), "duplicate field")
    return result


def reject(_):
    raise ValueError("nonfinite number")


def decode(data):
    return json.loads(data.decode("utf-8"), object_pairs_hook=unique, parse_constant=reject)


def save(path, obj):
    data = wire(obj)
    with path.open("xb") as file:
        file.write(data)
    return sha(data)


def read(path, pin=None):
    raw = path.read_bytes()
    if pin is not None:
        check(sha(raw) == pin, "digest mismatch: "+path.name)
    doc = decode(raw)
    check(wire(doc) == raw, "noncanonical receipt")
    return doc


@lru_cache(None)
def query(name):
    text = (HERE/"queries"/(name+".rq")).read_bytes()
    check(sha(text) == REQUESTS[name], "query source changed")
    # All four pinned, string-free templates use line breaks only between tokens.
    return b" ".join(line.strip() for line in text.splitlines())


def products(name):
    # Product features are a set (workload.py). Membership repeats every 40.
    if name in ("feature7", "feature3"):
        feature = int(name[-1])
        residues = [p for p in range(40) if feature in {p, (7*p+3) % 40, (13*p+11) % 40}]
        check(residues == {7: [7, 12], 3: [0, 3, 24]}[feature], "feature residues")
        products = (p for i in residues for p in range(i, 880000, 40))
    else:
        classes = {"types4": [0, 20, 40, 60], "types3": [0, 20, 40]}[name]
        products = (start + 1000*c + j for start in range(0, 880000, 80000)
                    for c in classes for j in range(1000))
    return products


def counts(name):
    totals, makers = Counter(), defaultdict(set)
    for p in products(name):
        producer = (7*p + 1) % 11000
        code = COUNTRIES[producer % 10]
        totals[code] += 1
        makers[code].add(producer)
    return {k: (totals[k], len(makers[k])) for k in totals}


@lru_cache(None)
def oracle(name):
    if name in ("feature7", "feature3"):
        codes = ("CA", "US") if name == "feature7" else ("CH", "DE", "GB")
        expected = {c: (22000, 275) for c in codes}
    else:
        expected = {c: ({"types4": 4400, "types3": 3300}[name], 1100) for c in COUNTRIES}
    check(counts(name) == expected, "enumeration and closed form disagree")
    def integer(n):
        return dict(type="literal", datatype="http://www.w3.org/2001/XMLSchema#integer", value=str(n))
    return [dict(country=dict(type="uri", value="http://downlode.org/rdf/iso-3166/countries#"+country),
                 products=integer(n), makers=integer(m)) for country, (n, m) in sorted(expected.items())]


def references():
    return {name: dict(original=REQUESTS[name], sent=sha(query(name)),
                       ordered=sha(wire(oracle(name))), rows=len(oracle(name))) for name in CASES}


def grade(name, body):
    check(0 < len(body) <= LIMITS["max_bytes"], "body size")
    doc = decode(body)
    check(type(doc) is dict and doc.keys() == {"head", "results"}, "wrong document")
    head, results = doc["head"], doc["results"]
    check(type(head) is dict and head.keys() == {"vars"} and type(head["vars"]) is list
          and all(type(x) is str for x in head["vars"]) and sorted(head["vars"]) == sorted(FIELDS),
          "wrong projection")
    check(type(results) is dict and results.keys() == {"bindings"}
          and type(results["bindings"]) is list, "wrong results")
    rows = results["bindings"]
    expected = oracle(name)
    check(Counter(map(wire, rows)) == Counter(map(wire, expected)), "typed bag mismatch")
    check(wire(rows) == wire(expected), "incorrect ORDER BY")
    return dict(rows=len(rows), ordered=sha(wire(rows)), bag=sha(b"".join(sorted(map(wire, rows)))),
                body=sha(body), columns=head["vars"])


def runs(panel, arm):
    """Only the prior changes. Every target and repeat explicitly requests Off."""
    check(panel in PANELS and arm in ARMS, "treatment")
    a = "types3" if panel == "bypass" else "types4"
    b = "feature3" if panel == "heldout" else "feature7"
    return [dict(role=r, case=c, choice=t) for r, c, t in
            [("prior", a, arm[0]), ("target", b, "O"), ("repeat", b, "O")]]


def frame(item):
    query_bytes = query(item["case"])
    check(item["choice"] in POLICY and not set(query_bytes).intersection(b"\n\r\t"), "framing")
    return item["choice"].encode("ascii") + b"\t" + query_bytes


# A Hamiltonian path on the nine panel/capacity cells. Add row and column
# offsets separately modulo 3. No two successive pairs share a row or column.
PATH = (0, 4, 6, 2, 7, 5, 1, 8, 3)
SHIFTS = (1, 0, 7, 5, 1, 8, 6, 5, 3, 2, 7, 8, 3, 2, 6, 4)
FAMILIES = "ABBABAABBAABABBA"
MEASURES = {"prior": ("prior",), "target": ("target",), "repeat": ("repeat",),
            "prior_target": ("prior", "target"), "all": ("prior", "target", "repeat")}


def order(shift, family):
    # A and B use all translations except (0,0) and (1,1) respectively.
    # Membership on the diagonal is invariant under the difference.
    for cell in PATH:
        row = (cell//3 + shift//3) % 3
        col = (cell + shift) % 3
        first_fo = (row == col) != (family == "B")
        for arm in ARMS[::-1] if first_fo else ARMS:
            yield PANELS[row], CAPACITIES[col], arm


def schedule():
    jobs = []

    def launch(phase, block, cells):
        for panel, cache, arm in cells:
            jobs.append(dict(slot=len(jobs), phase=phase, block=block, mode="ids", arm=arm,
                             panel=panel, turns=runs(panel, arm), cache_mb=cache, trace=phase != "timed"))

    diagnostics = list(order(0, "A"))
    launch("before", -1, diagnostics)
    for block, (shift, family) in enumerate(zip(SHIFTS, FAMILIES, strict=True)):
        launch("timed", block, order(shift, family))
    launch("after", BLOCKS, reversed(diagnostics))
    return jobs


def options(job, base):
    cache = job["cache_mb"]
    check(type(cache) is int and cache in CAPACITIES and job["trace"] is (job["phase"] != "timed"),
          "invalid assignment")
    return SimpleNamespace(**LIMITS, cache_mb=cache, store=base, isolate_policies=True, trace=job["trace"])


def expected_launch(job, exe, base, scratch, port):
    args = options(job, base)
    check(job["mode"] == "ids" and port is None, "wrong transport")
    cmd = [exe, base, str(args.cache_mb), str(args.timeout), str(args.memory_mb),
           str(args.max_rows), str(args.max_bytes)]
    env = dict(BASE_ENV, TRIPLELIGHT_HOST="127.0.0.1", TRIPLELIGHT_SCRATCH_DIR=scratch)
    if job["trace"]:
        env[TRACE] = env[CACHE] = "1"
    return dict(argv=cmd, env=env, port=None)


COUNTERS = "merges pso completed accepted declined considered selected skipped fence_hits incomplete".split()


def observe(job, item, raw):
    """Require one route and one cache line on diagnostics and silence on timed calls."""
    if not job["trace"]:
        check(raw == b"", "unexpected diagnostic output")
        return None
    name, choice = item["case"], item["choice"]
    check(len(raw) <= 2048 and raw.count(b"\n") == 2 and raw.endswith(b"\n"), "trace envelope")
    marker, cache = raw[:-1].split(b"\n")
    check(cache.startswith(b"cache454 "), "missing cache deltas")
    counters = decode(cache[9:])
    check(type(counters) is list and len(counters) == 9
          and all(type(v) is list and len(v) == 5 and
                  all(type(x) is int and 0 <= x < 2**64 for x in v) for v in counters)
          and cache == b"cache454 " + str(counters).encode("ascii"), "cache encoding")
    check(any(any(v) for v in counters), "inactive cache instrumentation")
    raw = marker + b"\n"
    check(choice in POLICY and 0 < len(raw) <= 512 and raw.endswith(b"\n"), "diagnostic length")
    items = raw[:-1].decode("ascii").split(" ")
    check(items[0] == "merge_sip_v1", "unknown diagnostic")
    pairs = [x.split("=") for x in items[1:]]
    fields = ["entry", "request", "effective", "status", "route"] + COUNTERS
    check(all(len(v) == 2 for v in pairs) and [v[0] for v in pairs] == fields,
          "extra, missing or reordered fields")
    data = dict(pairs)
    for k in COUNTERS:
        v = data[k]
        check(re.fullmatch("0|[1-9][0-9]{0,19}", v) and int(v) < 2**64, "numeric encoding")
        data[k] = int(v)
    check(data["entry"] == "query", "wrong evaluator")
    check(data["request"] == data["effective"] == POLICY[choice], "policy drift")
    check(data["status"] == "ok" and data["incomplete"] == 0
          and data["merges"] >= data["pso"] == data["completed"], "incomplete evaluation")
    check(data["selected"] + data["skipped"] == data["considered"], "coverage arithmetic")
    pso = data["pso"]
    if pso:
        # Inspect PSO itself; dictionary-only traffic cannot certify its instrumentation.
        check(sum(counters[2][:2]) > 0, "inactive PSO cache signal")
    offers = data["accepted"] + data["declined"]
    if choice == "F":
        check(pso <= offers and (pso or not offers), "merge count exceeds offers")
    else:
        check(offers == 0, "off offered a fence")
    if data["accepted"]:
        n = data["accepted"]
        check(4*n <= data["considered"] <= 4096*n and
              data["fence_hits"] <= data["selected"] and 2*data["selected"] <= data["considered"],
              "invalid accepted coverage")
    else:
        check(not any(data[k] for k in ("considered", "selected", "skipped", "fence_hits")),
              "unbound coverage")
    if not pso:
        route = "other" if data["merges"] else "absent"
    elif choice == "O":
        route = "off"
    else:
        route = ("declined" if not data["accepted"] else
                 "mixed" if data["declined"] else "accepted")
    check(data["route"] == route, "incoherent route")
    # Only the previously known treatment and sham routes are required.
    # No gate on observed counts, predicted signs, hit rates or Feature3 placement.
    if name == "types3":
        check(route == "absent", "unexpected merge on negative control")
    elif name == "types4":
        check(route == ("off" if choice == "O" else "accepted"), "wrong prior treatment")
    elif name == "feature7":
        check(choice == "O" and route == "off", "wrong target treatment")
    else:
        check(name == "feature3" and choice == "O", "unknown held-out request")
    data["cache"] = counters
    return data
