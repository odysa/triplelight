"""Fixed BI11 supplier panel. No live engine or file access on import."""

from collections import Counter, defaultdict
from functools import lru_cache
from hashlib import sha256
from itertools import permutations
import json
from pathlib import Path
import re
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
MODES = ("ids", "owned", "http")
ARMS = "SUOF"
POLICY = dict(S=None, U=None, O="off", F="fence")
CASES = ("types4", "feature7", "types3")
REQUESTS = dict(types4="730a458395c415141c9fc0410ede1abd10d2c9998a7b140c3101116259d7492a",
                feature7="a4a36793eb15890bf3e74d7819b9f553f6c364acf82beb07aa6d4bd568e71c80",
                types3="b9fae9759ff6d314e08392bcf81df263777cf2a90fd40c5ab6c878d1aeb12bb9")
LIMITS = dict(cache_mb=256, timeout=10, grace=3, startup_timeout=30, memory_mb=1024,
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


def query(name):
    text = (HERE/"queries"/(name+".rq")).read_bytes()
    check(sha(text) == REQUESTS[name], "query source changed")
    # All three pinned, string-free templates use line breaks only between tokens.
    return b" ".join(line.strip() for line in text.splitlines())


def products(name):
    # Enumerate only products selected by the generator. Distinct features on
    # a single product are a set, even if two source expressions produce 7.
    if name == "feature7":
        residues = [p for p in range(40) if 7 in {p, (7*p+3) % 40, (13*p+11) % 40}]
        check(residues == [7, 12], "feature residues")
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
    if name == "feature7":
        expected = {"CA": (22000, 275), "US": (22000, 275)}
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


def schedule():
    jobs = []
    def group(phase, block, api, order, cases):
        for arm in order:
            jobs.append(dict(slot=len(jobs), phase=phase, block=block, mode=api, arm=arm,
                             cases=list(cases)*2, trace=phase != "timed" and arm in "OF"))
    for api in MODES:
        group("before", -1, api, ARMS, CASES)
    # Each mirrored pair shares its three-query permutation. Across twelve
    # blocks every arm/API combination occupies each launch position once.
    orders = list(permutations(CASES))
    api_orders = list(permutations(range(3)))
    for b in range(12):
        pair, mirror = divmod(b, 2)
        sequence = api_orders[pair]
        parity = sum(x > y for i, x in enumerate(sequence) for y in sequence[i+1:]) % 2
        for api in sequence:
            arms = ("SUFO", "UOSF")[(parity+api) % 2]
            group("timed", b, MODES[api], arms[::-1] if mirror else arms,
                  orders[(pair+2*api) % 6])
    for api in MODES[::-1]:
        group("after", 12, api, ARMS[::-1], CASES[::-1])
    return jobs


def options(job, base):
    return SimpleNamespace(**LIMITS, store=base, isolate_policies=True,
                           trace_merge_sip=job["trace"], merge_sip=POLICY[job["arm"]])


def expected_launch(job, exe, base, scratch, port):
    args = options(job, base)
    cmd = [exe]
    if job["mode"] == "http":
        check(type(port) is int and 0 < port < 65536, "bad loopback port")
        cmd += ["serve", base, str(port), "--disk", "--no-stats",
                f"--cache-mb={args.cache_mb}", f"--query-memory-mb={args.memory_mb}",
                f"--query-timeout={args.timeout}"]
    else:
        check(port is None, "unexpected port")
        if job["mode"] == "owned":
            cmd += ["owned-v1"]
        cmd += [base, str(args.cache_mb), str(args.timeout), str(args.memory_mb),
                str(args.max_rows), str(args.max_bytes)]
    env = dict(BASE_ENV, TRIPLELIGHT_HOST="127.0.0.1", TRIPLELIGHT_SCRATCH_DIR=scratch)
    if args.merge_sip:
        cmd.append("--merge-sip="+args.merge_sip)
    if job["trace"]:
        check(args.merge_sip is not None, "trace without an explicit treatment")
        env[TRACE] = "1"
    return dict(argv=cmd, env=env, port=port)


COUNTERS = "merges pso completed accepted declined considered selected skipped fence_hits incomplete".split()


def observe(job, name, raw):
    """One complete line per explicit diagnostic, no tracing on unset or timed calls."""
    if not job["trace"]:
        check(raw == b"", "unexpected diagnostic output")
        return None
    check(job["arm"] in "OF" and 0 < len(raw) <= 512 and raw.endswith(b"\n"), "diagnostic length")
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
    check(data["entry"] == ("json" if job["mode"] == "http" else "query"), "wrong evaluator")
    check(data["request"] == data["effective"] == POLICY[job["arm"]], "policy drift")
    check(data["status"] == "ok" and data["incomplete"] == 0
          and data["merges"] >= data["pso"] == data["completed"], "incomplete evaluation")
    check(data["selected"] + data["skipped"] == data["considered"], "coverage arithmetic")
    zeros = (0, 0, 0, 0, 0, 0)
    if name in ("count", "types3"):
        route, values = "absent", zeros
        check(data["merges"] == 0, "unexpected merge on negative control")
    else:
        check(name in ("types4", "feature7") and data["pso"] > 0, "PSO bypass")
        if job["arm"] == "O":
            route, values = "off", zeros
        elif name == "feature7":
            route, values = "declined", (0, 6, 0, 0, 0, 0)
        else:
            route, values = "accepted", (6, 0, 3443, 1091, 2352, 176)
    check(data["route"] == route and tuple(data[k] for k in COUNTERS[3:-1]) == values,
          "unexpected route or geometry")
    return data
