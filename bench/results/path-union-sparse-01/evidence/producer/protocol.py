"""Frozen assignment, process policy and trace/response checks shared by capture and replay."""

from hashlib import file_digest
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import adversary
from suite import prepare, check, wire, digest, require, unique
from accounting import ARMS as ARMS, marker as marker, compare_markers as compare_markers

HERE = Path(__file__).resolve().parent
APIS = {"ids": "wdbench-ids", "http": "triplelight"}
PREFLIGHT = len(ARMS) * len(APIS)
# Six translated Williams rows and their mirrors, paired with reversed
# query order. For six arms each mirror also occurs as a translated row.
TREATMENTS = "SUITVK"
BASE = (0, 1, 5, 2, 4, 3)
LATIN = tuple(
    "".join(TREATMENTS[(shift + i) % len(TREATMENTS)] for i in offsets)
    for shift in range(len(TREATMENTS))
    for offsets in (BASE, BASE[::-1])
)
ROWS = 100_000
BYTES = 32 << 20
VERSION = "union-return-361-v1"
# Preserve the former query-order seed.
ORDER_SEED = "union-return-342-v1"
RANGES = {
    "memory_mib": (1, 1024),
    "timeout": (1, 60),
    "cache_mib": (1, 512),
    "cycles": (0, 4),
    "threads": (1, 8),
}


def read(data):
    obj = json.loads(data.decode(), object_pairs_hook=unique)
    require(data == wire(obj), "noncanonical JSON")
    return obj


def sha(path):
    with path.open("rb") as h:
        return file_digest(h, "sha256").hexdigest()


def manifest():
    listed = [
        "protocol.py",
        "accounting.py",
        "membership.py",
        "check_inputs.py",
        "profiles.tsv",
        "adversary.tsv",
        "adversary.py",
        "suite.py",
        "runner.py",
        "report.py",
        "tests.py",
        "SOURCE.sha256",
        "PATCH.sha256",
        "matrix.py",
        "support/worker.py",
        "support/framed.py",
        "support/LICENSE",
        "README.md",
    ]
    return {name: sha(HERE / name) for name in listed}


def require_bound():
    for name in ("PATCH.sha256", "SOURCE.sha256"):
        lines = (HERE / name).read_text().splitlines()
        require(lines and all(len(line) > 66 and line[64:66] == "  " and
                              all(c in "0123456789abcdef" for c in line[:64]) for line in lines),
                "unbound source template, run matrix.py bind in a new directory first")


def binaries(stock, patch):
    require_bound()
    out = {}
    for label, base in zip(("stock", "patch"), (stock, patch), strict=True):
        out[label] = {}
        for api, program in APIS.items():
            path = (base / program).resolve(strict=True)
            require(path.is_file() and os.access(path, os.X_OK), f"not executable {path}")
            out[label][api] = dict(path=str(path), sha=sha(path))
    require(len({item["sha"] for builds in out.values() for item in builds.values()}) == 4,
            "identical executable assignments")
    return out


def schedule(cases, cycles):
    jobs = []
    timed = [q for q, d in cases.items() if d["group"]]
    for block in range(len(LATIN) * cycles + 1):
        if block == 0:
            order = sorted(cases)
            row = TREATMENTS
        else:
            row = LATIN[(block - 1) % len(LATIN)]
            seed = f"{ORDER_SEED}:{(block - 1) // 2}:"
            order = sorted(timed, key=lambda q: digest((seed + q).encode()), reverse=block % 2 == 0)
        for api in APIS if block % 2 else reversed(APIS):
            for arm in row if api == "ids" else row[::-1]:
                jobs.append(dict(name=f"{len(jobs) + 1:03d}", block=block, api=api, arm=arm, order=order))
    return jobs


def calls(job):
    for p in ("first", "repeat") if job["block"] else ("diagnostic",):
        for name in job["order"]:
            yield (p, name)


def experiment(config, bins):
    require(set(config) == RANGES.keys() | {"scale", "pressure", "boundary_depth"}, "configuration keys")
    for key, (lo, hi) in RANGES.items():
        require(type(config[key]) is int and lo <= config[key] <= hi, key)
    depth = config["boundary_depth"]
    if depth or config["pressure"]:
        require(config["cycles"] == 0, "pressure and boundary are diagnosis only")
    if depth == 8194:
        require(config["memory_mib"] == 1, "deep refusal guard requires 1 MiB")
    if config["scale"] == 0:
        require(wire(config) == wire(dict(scale=0, pressure=0, boundary_depth=0, memory_mib=1,
                                          cycles=0, threads=1, cache_mib=32, timeout=10)),
                "adversary config")
        data, cases = adversary.prepare()
        adversary.verify(data)
    else:
        data, cases = prepare(config["scale"], config["pressure"], depth)
    jobs = schedule(cases, config["cycles"])
    plan = dict(
        version=VERSION,
        config=config,
        kit=manifest(),
        binaries=bins,
        schedule=jobs,
        graph=digest(data),
        cases=digest(wire(cases)),
        triples=data.count(b"\n"),
        rows=ROWS,
        bytes=BYTES,
        assigned=sum(1 for job in jobs for _ in calls(job)),
    )
    return plan, data, cases


def load(folder, pin, live=False):
    raw = (folder / "plan.json").read_bytes()
    require(digest(raw) == pin, "plan digest")
    saved = read(raw)
    bins = saved["binaries"]
    if live:
        require_bound()
        for units in bins.values():
            for desc in units.values():
                path = Path(desc["path"])
                require(
                    path.is_file() and os.access(path, os.X_OK) and sha(path) == desc["sha"],
                    f"binary changed {path}",
                )
    plan, data, cases = experiment(saved["config"], bins)
    require(wire(plan) == raw, "version, assignment, kit or pin drift")
    require(
        (folder / "graph.nt").read_bytes() == data and (folder / "cases.json").read_bytes() == wire(cases),
        "graph or cases",
    )
    return plan, cases


def environment(plan, scratch, job=None):
    e = dict(
        LC_ALL="C",
        PATH="/usr/bin:/bin",
        TMPDIR=str(scratch),
        TRIPLELIGHT_SCRATCH_DIR=str(scratch),
        TRIPLELIGHT_HOST="127.0.0.1",
        RAYON_NUM_THREADS=str(plan["config"]["threads"]),
    )
    if job:
        mode = ARMS[job["arm"]]
        if mode:
            e.update(TL_PATH_UNION=mode)
        if not job["block"]:
            e.update(TL_PATH_UNION_TRACE="1")
    return e


def setup(plan, graph, output, step):
    cli = plan["binaries"]["stock"]["http"]["path"]
    store = str(output / "store")
    if step == "build":
        return [cli, "build-disk", str(graph), store, "--parallel-load=1", "--build-external", "--orders=4"]
    require(step == "verify", "setup step")
    return [
        cli,
        "verify",
        store,
        f"--cache-mb={plan['config']['cache_mib']}",
        f"--scratch={output / 'scratch'}",
    ]


def launch(plan, job, output, port):
    api = job["api"]
    path = plan["binaries"]["stock" if job["arm"] == "S" else "patch"][api]["path"]
    store = str(output / "store")
    c = plan["config"]
    cache, memory, timeout = map(str, (c["cache_mib"], c["memory_mib"], c["timeout"]))
    if api == "ids":
        require(port is None, "IDs port")
        return [path, store, cache, timeout, memory, str(ROWS), str(BYTES)]
    require(type(port) is int and 1024 <= port < 65536, "port")
    return [
        path,
        "serve",
        store,
        str(port),
        "--disk",
        "--no-stats",
        f"--cache-mb={cache}",
        f"--query-memory-mb={memory}",
        f"--query-timeout={timeout}",
    ]


def judge(job, case, rec, body, stderr, memory_mib):
    status = rec["status"]
    verdict = status
    details = {}
    if status == "ok":
        try:
            require(body is not None and len(body) <= BYTES, "response")
            n = rec.get("id_rows")
            require((type(n) is int) if job["api"] == "ids" else n is None, "row count field")
            verdict = check(case, body, n)
        except (ValueError, TypeError, AttributeError, KeyError, RecursionError) as exc:
            details["body_error"] = str(exc)
            verdict = "invalid_answer"
    else:
        require(body is None, "body on error")
    try:
        event = marker(job, case, stderr, memory_mib)
        details["event"] = event
    except ValueError as exc:
        details["trace_error"] = str(exc)
    good = verdict == "match" and status == "ok" and "trace_error" not in details
    pressure = case["policy"] == "pressure" and status == "memory_limit" and "trace_error" not in details
    return dict(verdict=verdict, admissible=good or pressure, correct=good, **details)
