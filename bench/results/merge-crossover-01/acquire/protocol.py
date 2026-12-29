"""Fixed BI11 supplier panel. No live engine or file access on import."""

from collections import Counter, defaultdict
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path
import re
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
PANELS = ("active", "bypass", "prewarm", "fresh")
ARMS = ("OO", "OF", "FF", "FO")
BLOCKS = 16
POLICY = dict(O="off", F="fence")
CACHE = "TRIPLELIGHT_TRACE_BLOCK_CACHE"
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


def runs(panel, arm):
    """Rows are role, query and actual request policy. Fresh has no prior."""
    check(panel in PANELS and arm in ARMS, "treatment")
    a, b = arm
    pre = {"active": [("prior", "types4", a)],
           "bypass": [("prior", "types3", a)],
           "prewarm": [("warm", "feature7", "O"), ("prior", "types4", a)],
           "fresh": []}[panel]
    return [dict(role=r, case=c, choice=k) for r, c, k in
            pre + [("target", "feature7", b), ("repeat", "feature7", b)]]


def frame(item):
    query_bytes = query(item["case"])
    check(item["choice"] in POLICY and not set(query_bytes).intersection(b"\n\r\t"), "framing")
    return item["choice"].encode("ascii") + b"\t" + query_bytes


def study(cache):
    check(type(cache) is int and cache in (128, 256, 384), "unregistered cache")
    return "primary" if cache == 256 else "diagnostic"


def schedule(cache=256):
    kind = study(cache)
    jobs = []
    def order(sequence, shift):
        return [sequence[(shift+i) % 4] for i in (0, 1, 3, 2)]
    def launch(phase, block, panels):
        for panel in panels:
            if phase == "timed":
                arms = order(ARMS, block//4 - block%4 + PANELS.index(panel))
            else:
                arms = ARMS if phase == "before" else ARMS[::-1]
            for arm in arms:
                jobs.append(dict(slot=len(jobs), phase=phase, block=block, mode="ids", arm=arm,
                                 panel=panel, turns=runs(panel, arm), cache_mb=cache, trace=phase != "timed"))
    launch("before", -1, PANELS)
    if kind == "primary":
        for block in range(BLOCKS):
            launch("timed", block, order(PANELS, block % 4))
    launch("after", BLOCKS, PANELS[::-1])
    return jobs


def options(job, base):
    cache = job["cache_mb"]
    check(job["trace"] is (job["phase"] != "timed") and
          (study(cache) == "primary" or job["trace"]), "invalid diagnostic assignment")
    return SimpleNamespace(**dict(LIMITS, cache_mb=cache), store=base,
                           isolate_policies=True, trace=job["trace"])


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
    zeros = (0, 0, 0, 0, 0, 0)
    if name == "types3":
        route, values = "absent", zeros
        check(data["merges"] == 0, "unexpected merge on negative control")
    else:
        check(name in ("types4", "feature7") and data["pso"] > 0, "PSO bypass")
        if choice == "O":
            route, values = "off", zeros
        elif name == "feature7":
            route, values = "declined", (0, 6, 0, 0, 0, 0)
        else:
            route, values = "accepted", (6, 0, 3443, 1091, 2352, 176)
    check(data["route"] == route and tuple(data[k] for k in COUNTERS[3:-1]) == values,
          "unexpected route or geometry")
    data["cache"] = counters
    return data
