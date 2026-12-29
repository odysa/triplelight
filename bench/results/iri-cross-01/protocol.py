"""Offline BI11 contract adapted from the frozen acquisition policy. No engine calls."""

from collections import Counter, defaultdict
from functools import lru_cache
from hashlib import sha256
from itertools import product
from pathlib import Path
from types import SimpleNamespace
import json

HERE = Path(__file__).resolve().parent
MODES = ("ids", "owned", "http")
PANELS = {"A": ("types4", "types3", "feature7"),
          "B": ("types4", "feature7", "feature3"),
          "C": ("types4", "feature7", "feature3"),
          "D": ("types4", "types3", "feature7")}
BLOCKS = (4, 6, 8)
JENA = "ad7a3720d60ca72117077cfc6c6087542a3939ed64f404b1a17af66594f30dd6"
GRAPH = "9f39847f0d8dd263991e47b8147121fe54b6a67e2aad1cc6f7a925b59fd23ca9"
CASES = ("types4", "feature7", "types3", "feature3")
REQUESTS = dict(types4="730a458395c415141c9fc0410ede1abd10d2c9998a7b140c3101116259d7492a",
                feature7="a4a36793eb15890bf3e74d7819b9f553f6c364acf82beb07aa6d4bd568e71c80",
                feature3="b967637c0301a3d4b3add0ece99fec975287a7e8471d0b04819ef82e931ab6ab",
                types3="b9fae9759ff6d314e08392bcf81df263777cf2a90fd40c5ab6c878d1aeb12bb9")
LIMITS = dict(cache_mb=256, timeout=10, grace=3, startup_timeout=30, memory_mb=1024,
              max_rows=128, max_bytes=65536, expected_triples=101277080)
BASE_ENV = dict(PATH="/usr/bin:/bin", LC_ALL="C", LANG="C", TZ="UTC", RAYON_NUM_THREADS="1")
COUNTRIES = "US GB DE FR JP CA AU NL SE CH".split()
FIELDS = ["country", "products", "makers"]


def check(test, message):
    if not test:
        raise ValueError(message)


def sha(data):
    return sha256(data).hexdigest()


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


def read(path, pin):
    raw = path.read_bytes()
    check(sha(raw) == pin, "digest mismatch: "+path.name)
    doc = decode(raw)
    check(wire(doc) == raw, "noncanonical receipt")
    return doc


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


KIT = "faa8804f1573c7b3b3b5bb612d2fdbfd7849ff716102f78ace24708e9208cdeb"
MANIFEST = "7538e3defd359a7c9dc78e382b3536abbe1be6f6cec4062a710ae41c4824d578"
ORIGINAL = {
    "A": "4b67994644b46c5734fd533b5d4de0d83c9d10d00b26a6c95d2e8daa57db9c9a",
    "B": "0c9267d77cf2a79c55d2cbee966bb67de661e2583146e57ac4de0b8733cf7dd4",
    "C": "8225125304fcc14b98c27b66d1aaa4a723dd1d3e2d58a3059bdac566e0c82c5b",
    "D": "81942f55eaf70b361773fab8fac32237944a6e0ef0abe3956814aa08e854ed93"
}
BINARY = {
    "candidate": "3194757edbff31f56a2c4d68f3fd0a76c2645925ae7e116c629179f87e4ebbe8",
    "stock": "644651d96727f45cc33f8fddab2621996075fa2884708719a662df59eaf7bdae",
}
TIME = 1800
KIT_D = "e4a5b03242dd1d2e88c6517808e1d2cb3ee21c97da5a54a5c224f0851c03fc85"


def kit(panel):
    return ("bi11-lane-521-v1", KIT_D) if panel == "D" else ("bi11-lane-504-v1", KIT)



DISK = dict(min_free=2 << 30, session_bytes=256 << 20, file_bytes=4 << 20)


@lru_cache(None)
def jena_body(name):
    """Recreate ARQ's exact whitespace, field order and term order for this fixed schema."""
    parts = []
    for row in oracle(name):
        fields = []
        for key, term in row.items():
            term_text = ' , '.join(f'"{k}": "{v}"' for k, v in term.items())
            fields.append(f'        "{key}": {{ {term_text} }}')
        parts.append("      { \n" + " ,\n".join(fields) + "\n      }")
    text = ('{ "head": {\n    "vars": [ "country" , "products" , "makers" ]\n  } ,\n'
            '  "results": {\n    "bindings": [\n' + " ,\n".join(parts) + '\n    ]\n  }\n}\n')
    return text.encode("ascii")


@lru_cache(None)
def engine_body(name):
    """All three workers emit unindented JSON, value before datatype for typed literals."""
    rows = [{k: {attr: term[attr] for attr in ("type", "value", "datatype") if attr in term}
             for k, term in row.items()} for row in oracle(name)]
    document = dict(head=dict(vars=FIELDS), results=dict(bindings=rows))
    return json.dumps(document, separators=(",", ":")).encode("ascii")


@lru_cache(None)
def java_records():
    raw = (HERE/"jena-capture.sha256").read_bytes()
    check(sha(raw) == JENA, "Jena capture manifest")
    hashes = unique([(k, h) for h, k in (line.split("  ") for line in raw.decode().splitlines())])
    ledger = (HERE/"jena-ledger.tsv").read_bytes()
    check(sha(ledger) == hashes["ledger.tsv"], "Jena capture ledger")
    lines = ledger.decode("ascii").splitlines()
    check(lines[0] == "engine\t5.4.0\t21\t1\ttrue" and lines[-1] == "end\t0"
          and lines[1].split("\t")[:3] == ["projection", GRAPH, "4477080"], "Jena projection")
    records = {}
    for case, line in zip(CASES, lines[2:-1], strict=True):
        sent = line.split("\t")[2]
        token = hashes["answers/" + case + ".srj"]
        check(line.split("\t") == ["query",case,sent,"ok",token,str(len(jena_body(case))),"-"],
              "Jena status or length")
        records[case] = sent, token
    return records


@lru_cache(None)
def reference(name):
    sent, jena = java_records()[name]
    rows = oracle(name)
    check(sha(jena_body(name)) == jena and decode(jena_body(name)) == decode(engine_body(name)),
          "typed rows must reconstruct the independent Java digest")
    return dict(original=REQUESTS[name], sent=sent, jena=jena, ordered=sha(wire(rows)),
                bag=sha(b"".join(sorted(map(wire, rows)))), rows=len(rows))


def references():
    return {name: reference(name) for name in CASES}


def grade(name, body):
    check(0 < len(body) <= LIMITS["max_bytes"], "body size")
    doc = decode(body)
    check(type(doc) is dict and doc.keys() == {"head", "results"}
          and doc["head"] == {"vars": FIELDS}, "projection or head")
    result = doc["results"]
    check(type(result) is dict and result.keys() == {"bindings"}
          and type(result["bindings"]) is list, "wrong result fields")
    rows, expected = result["bindings"], oracle(name)
    check(Counter(map(wire, rows)) == Counter(map(wire, expected)), "typed bag mismatch")
    check(wire(rows) == wire(expected), "incorrect ORDER BY")
    ref = reference(name)
    return dict(rows=len(rows), ordered=sha(wire(rows)),
                bag=sha(b"".join(sorted(map(wire, rows)))), jena=ref["jena"])


def policies(panel, stock=False):
    """Every omitted key must be absent in the child, including during guards."""
    check(panel in PANELS and type(stock) is bool, "panel or stock")
    arms = {"stock": {}} if stock else {}
    if panel == "A" or stock:
        arms["unset"] = {}
    if panel == "D":
        for seed in ("ids", "ordered", "postings"):
            arms[seed] = dict(TL_IRI_IN=seed)
            arms[seed+"-checked"] = dict(TL_IRI_IN=seed, TL_MERGE_STEP="checked")
            arms[seed+"-gather"] = dict(TL_IRI_IN=seed, TL_SUBJECT_ACCESS="gather")
    elif panel == "A":
        for seed in ("ids", "postings", "ordered"):
            arms[seed] = dict(TL_IRI_IN=seed)
    else:
        for fence in (False, True):
            base = dict(TL_IRI_IN="ids")
            if fence:
                base["TL_MERGE_SIP"] = "fence"
            arms["fence" if fence else "plain"] = base
            if panel == "B":
                for step in ("linear", "gallop", "checked"):
                    arms[("fence-" if fence else "") + step] = dict(base, TL_MERGE_STEP=step)
        if panel == "C":
            for access in ("span", "decode", "gather"):
                arms[access] = dict(TL_IRI_IN="ids", TL_SUBJECT_ACCESS=access)
    return arms


def rotate(items, start):
    # Williams row, alternating distances +1, -1, +2, -2, ...
    offsets = ((i+1)//2 if i % 2 else -i//2 for i in range(len(items)))
    return [items[(start+k) % len(items)] for k in offsets]


def schedule(panel, blocks, stock=False):
    check(type(blocks) is int and blocks in BLOCKS, "unsupported block count")
    arms = tuple(policies(panel, stock))
    groups = list(product(MODES, PANELS[panel]))
    jobs = []
    for b in range(-1, blocks+1):
        phase = "before" if b < 0 else "after" if b == blocks else "timed"
        mirror = phase == "after" or phase == "timed" and b % 2
        pair = b//2 if phase == "timed" else blocks//2
        batch = []
        for k in rotate(list(range(len(groups))), 4*pair):
            mode, case = groups[k]
            for arm in rotate(arms, pair+k):
                batch.append(dict(mode=mode, case=case, arm=arm))
        if mirror:
            batch.reverse()
        for position, cell in enumerate(batch):
            jobs.append(dict(slot=len(jobs), phase=phase, block=b, position=position, **cell))
    return jobs


def options(base):
    return SimpleNamespace(**LIMITS, store=base)


def environment(reg, job):
    # Pass this explicit map to the unmodified worker. Never inherit from os.environ.
    return {**BASE_ENV, **reg["policies"][job["arm"]]}


def expected_launch(reg, job, exe, scratch, port):
    """Independent launch contract, reconstructed from label and fixed protocol."""
    args = options(reg["base"])
    cmd = [exe]
    if job["mode"] == "http":
        check(type(port) is int and 0 < port < 65536, "bad loopback port")
        cmd += ["serve", args.store, str(port), "--disk", "--no-stats",
                f"--cache-mb={args.cache_mb}", f"--query-memory-mb={args.memory_mb}",
                f"--query-timeout={args.timeout}"]
    else:
        check(port is None and job["mode"] in MODES, "unexpected port or mode")
        if job["mode"] == "owned":
            cmd += ["owned-v1"]
        cmd += [args.store, str(args.cache_mb), str(args.timeout), str(args.memory_mb),
                str(args.max_rows), str(args.max_bytes)]
    controls = policies(reg["panel"], "stock" in reg["builds"])[job["arm"]]
    env = dict(BASE_ENV, TRIPLELIGHT_HOST="127.0.0.1", TRIPLELIGHT_SCRATCH_DIR=scratch, **controls)
    return dict(argv=cmd, env=env, port=port)
