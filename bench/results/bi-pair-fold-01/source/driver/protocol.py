"""Immutable panel, independent answers, process selection and crossover."""
from hashlib import sha256, file_digest
from itertools import islice
import json
from pathlib import Path

import oracle as o
from oracle import require, Q1, Q3, Q4

HERE = Path(__file__).resolve().parent
HEAD = "266f6f927afbfea2b918d85f82c35abbbf8e372b"
VERSION = "bi-pair-425-v1"
ARM = dict(S=None, O=None, J="projection", P="prefix")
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


def products(tied):
    # At scale 1 ordinary columns enumerate products on the first subject
    # carrying each predicate value. Review suffixes are ordered with '>'.
    if not tied:
        return o.lexical_products(80_000)
    def names(prefix):
        if prefix < 1_600_000:
            for digit in range(10):
                yield from names(10 * prefix + digit)
            yield prefix
    def encounter():
        seen = {0}
        yield 0
        for digit in range(1, 10):
            for review in names(digit):
                p = review % 80_000
                if p not in seen:
                    seen.add(p)
                    yield p
    return encounter()


def guard_truth(key):
    def counts(p):
        months = [(p + i * 80_005) % 12 + 1 for i in range(20)]
        return sum(4 <= m < 6 for m in months), sum(2 <= m < 4 for m in months)
    def literal(n):
        return dict(type="literal", value=str(n), datatype=o.XSD + "integer")
    descending = key == "key_desc"
    source = products(key in BYPASS)
    if descending:
        # Descending decimal IRI names, children before their proper prefix.
        def walk(p):
            if p < 80_000:
                for d in reversed(range(10)):
                    yield from walk(10 * p + d)
                yield p
        source = (p for i in range(9, 0, -1) for p in walk(i))
    start = 3 if key == "key_asc" else 0
    rows = []
    for p in islice(source, start, start + 10):
        left, right = counts(p)
        require(left and right, "unexpected filtered group")
        row = dict(product=dict(type="uri", value=f"http://bsbm.org/Product{p}"),
                   monthCount=literal(left), monthBeforeCount=literal(right))
        if key not in ("missing", "error_limit"):
            row["score"] = literal(0)
        rows.append(row)
    body = dict(head=dict(vars=["product","score","monthBeforeCount","monthCount"]),
                results=dict(bindings=rows))
    return o.inspect(wire(body))


def references():
    result = {}
    for suite in DATABASES:
        refs = o.references(suite)
        if suite == "bsbm":
            refs.update({name: guard_truth(name) for name in GUARD[3:]})
        result[suite] = refs
    return result


def jobs():
    # The two fresh rows mirror each other, as do the two reopening rows.
    # Each immediate predecessor occurs once per arm within the four rows.
    for suite in ("bsbm", "bi11"):
        stages = ["replica"] + (["guard"] if suite == "bsbm" else []) + ["timed"] * 4
        block = 0
        for phase in stages:
            row = "SOJP"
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
