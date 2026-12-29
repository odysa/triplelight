"""Immutable panel, independent answers, process selection and crossover."""
from hashlib import sha256, file_digest
from itertools import islice
import json
from pathlib import Path

import oracle as o
from oracle import require, Q1, Q3, Q4

HERE = Path(__file__).resolve().parent
HEAD = "e2bd37c96d01721388d3878f0d349fba43295bdf"
TREES = {
    "base": "6ba4520e290aed681c2b696625ed3139e69e8577",
    "stock": "efe6326c15f76e8a45bd59ea1eea30cc59f6c2ab",
}
STOCK = {
    "ids": "9a7a394657ae03ef33b5b45e09d5017bf0caac2fd74a2045089060b79ea19245",
    "http": "d8a7627e8401df384754bf5d2143dd2f6cf46ed2d875c06780e44921789d108a",
}
VERSION = "bi-adaptive-453-v1"
ARM = dict(S=None, O=None, J="projection", A="adaptive")
APIS = dict(ids="examples/embedded_bench", http="triplelight")
DATABASES = json.loads((HERE / "inputs.json").read_bytes(), object_pairs_hook=o.unique)
TARGET = [Q3] * 6 + [Q1, Q4]
BYPASS = ("tie_limit", "error_limit")
GUARD = [Q3, Q3, "overlap", *BYPASS, "missing", "key_asc", "key_desc"]
SETTINGS = dict(threads=4, cache_mib=6144, memory_mib=None, session_timeout=450,
                startup_timeout=300, exchange_timeout=90, max_response=1 << 20)


def wire(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode() + b"\n"


def read(path):
    data = path.read_bytes()
    value = json.loads(data, object_pairs_hook=o.unique)
    require(wire(value) == data, "noncanonical JSON")
    return value


def write(path, value):
    with path.open("xb") as f:
        f.write(wire(value))


def digest(path):
    with path.open("rb") as f:
        return file_digest(f, "sha256").hexdigest()


def seal(root):
    return sha256(wire(files(root))).hexdigest()


def files(root):
    entries = {}
    for f in root.rglob("*"):
        require(not f.is_symlink(), "symbolic link in capture")
        if f.is_file():
            entries[str(f.relative_to(root))] = digest(f)
    return entries


def kit():
    package = files(HERE)
    sums = package.pop("SHA256SUMS")
    checks = "".join(package[k] + "  " + k + "\n" for k in sorted(package))
    require(checks.encode() == (HERE / "SHA256SUMS").read_bytes(), "kit changed")
    return sums


def decimal_order(n, *, descending=False):
    # A decimal IRI terminated by '>' sorts after all its descendants.
    # Raw descending IRI names use the same postorder with reversed digits.
    digits = range(9, -1, -1) if descending else range(10)

    def walk(prefix):
        if prefix < n:
            for digit in digits:
                yield from walk(10 * prefix + digit)
            yield prefix

    if not descending:
        yield 0
    for digit in digits:
        if digit:
            yield from walk(digit)
    if descending:
        yield 0


def products(n, key):
    if key == "key_desc":
        yield from decimal_order(n, descending=True)
    elif key not in BYPASS:
        yield from o.lexical_products(n)
    elif n == 80_000:
        # Column codes follow first occurrence in review-subject ID order.
        seen = set()
        for review in decimal_order(20 * n):
            p = review % n
            if p not in seen:
                seen.add(p)
                yield p
    else:
        # The scale-11 ordinary dense tile emits ascending key IDs.
        yield from decimal_order(n)


def guard_truth(suite, key):
    n = 80_000 * o.DATA[suite]["scale"]
    # Month counts repeat every twelve products. At scale 11 only
    # p == 1 mod 3 contributes to both windows, always with (5, 5).
    def counts(p):
        months = [(p + i * (n + 5)) % 12 + 1 for i in range(20)]
        return sum(4 <= m < 6 for m in months), sum(2 <= m < 4 for m in months)
    def literal(n):
        return dict(type="literal", value=str(n), datatype=o.XSD + "integer")
    classes = [counts(i) for i in range(12)]
    source = (p for p in products(n, key) if all(classes[p % 12]))
    start = 3 if key == "key_asc" else 0
    rows = []
    for p in islice(source, start, start + 10):
        left, right = classes[p % 12]
        row = dict(product=dict(type="uri", value=f"http://bsbm.org/Product{p}"),
                   monthCount=literal(left), monthBeforeCount=literal(right))
        if key not in ("missing", "error_limit"):
            row["score"] = literal(0)
        rows.append(row)
    require(len(rows) == 10, "guard slice cardinality")
    body = dict(head=dict(vars=["product","score","monthBeforeCount","monthCount"]),
                results=dict(bindings=rows))
    return o.inspect(wire(body))


def references():
    result = {}
    for suite in DATABASES:
        refs = o.references(suite)
        refs.update({name: guard_truth(suite, name) for name in GUARD[3:]})
        result[suite] = refs
    require(o.inspect((HERE/"prior-q4.json").read_bytes())["typed_sha256"] ==
            DATABASES["bi11"]["prior_q4"], "historical Q4 identity")
    return result


def jobs():
    # The two fresh rows mirror each other, as do the two reopening rows.
    # Each immediate predecessor occurs once per arm within the four rows.
    for suite in ("bsbm", "bi11"):
        stages = ["replica", "guard"] + ["timed"] * 4
        block = 0
        for phase in stages:
            row = "".join(ARM)
            if phase == "timed":
                row = "".join(row[(block+i) % 4] for i in (0, 1, 3, 2))
                block += 1
            reopen = bool(block and block % 2 == 0)
            for api in (reversed(APIS) if block > 2 else APIS):
                for position, arm in enumerate(row if api == "ids" else row[::-1]):
                    suffix = str((block + 1)//2) if block else phase
                    yield dict(suite=suite, api=api, arm=arm, phase=phase, block=block,
                               position=position, opening="reopen" if reopen else "fresh",
                               name=f"{suite}-{api}-{phase}{block}-{arm}",
                               store=f"{suite}-{api}-{suffix}-{arm}")


def queries(job):
    return GUARD if job["phase"] == "guard" else TARGET


def calls(job):
    return [(i, turn, key) for turn in (0, 1) for i, key in enumerate(queries(job))]


def command(plan, job, port):
    root = Path(plan["work"])
    store = root / "scratch" / job["store"]
    output = root / "captures" / job["name"]
    binary = plan["stock" if job["arm"] == "S" else "trial"][job["api"]]["file"]
    env = dict(PATH="/usr/bin:/bin", LC_ALL="C", TRIPLELIGHT_HOST="127.0.0.1",
               BENCH_CACHE_MIB=str(SETTINGS["cache_mib"]), RAYON_NUM_THREADS=str(SETTINGS["threads"]),
               TMPDIR=str(store), TRIPLELIGHT_SCRATCH_DIR=str(store))
    selector = ARM[job["arm"]]
    if selector:
        env.update(TL_PAIR_FOLD=selector)
    if job["phase"] != "timed":
        env.update(TRIPLELIGHT_TRACE_PLAN="1")
    if job["api"] == "ids":
        require(port is None, "embedded port")
        args = [binary, str(store), "ids", "passes", str(output / "answers")]
        args += [str(Path(plan["kit_path"]) / "queries" / (key+".rq")) for key in queries(job)]
    else:
        require(type(port) is int and 1024 <= port <= 65535, "invalid port")
        args = [binary, "serve", str(store / "base-0"), str(port), "--disk",
                f"--cache-mb={SETTINGS['cache_mib']}"]
    return dict(argv=args, env=env, cwd=str(output), port=port)
