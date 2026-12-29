"""Frozen assignment, process policy and trace/response checks shared by capture and replay."""

from hashlib import file_digest
import json
import os
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from suite import prepare, check, wire, digest, require, unique

HERE = Path(__file__).resolve().parent
ARMS = {"S": None, "U": None, "P": "packed", "C": "compact"}
APIS = {"ids": "wdbench-ids", "http": "triplelight"}
LATIN = ("SUCP", "UPSC", "PCUS", "CSPU")
ROWS = 100_000
BYTES = 32 << 20
VERSION = "union-return-342-v1"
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
        "suite.py",
        "runner.py",
        "report.py",
        "tests.py",
        "SOURCE.sha256",
        "support/worker.py",
        "support/framed.py",
        "support/LICENSE",
        "README.md",
    ]
    return {name: sha(HERE / name) for name in listed}


def binaries(stock, patch):
    out = {}
    for label, base in zip(("stock", "patch"), (stock, patch), strict=True):
        out[label] = {}
        for api, program in APIS.items():
            path = (base / program).resolve(strict=True)
            require(path.is_file() and os.access(path, os.X_OK), f"not executable {path}")
            out[label][api] = dict(path=str(path), sha=sha(path))
    for api in APIS:
        require(out["stock"][api]["sha"] != out["patch"][api]["sha"], f"identical stock and patch {api}")
    return out


def schedule(cases, cycles):
    jobs = []
    timed = [q for q, d in cases.items() if d["group"]]
    for block in range(4 * cycles + 1):
        if block == 0:
            order = sorted(cases)
            row = "SPUC"
        else:
            row = LATIN[(block - 1) % 4]
            seed = f"{VERSION}:{(block - 1) // 2}:"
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
    require(set(config) == RANGES.keys() | {"scale", "pressure"}, "configuration keys")
    for key, (lo, hi) in RANGES.items():
        require(type(config[key]) is int and lo <= config[key] <= hi, key)
    data, cases = prepare(config["scale"], config["pressure"])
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


FIELDS = "arms candidates scc_bytes count_seeks fill_seeks edge_seeks order_seeks rows".split()
TRACE = re.compile(
    r"DIAGONAL342 mode=(packed|compact) status=(accepted|declined)"
    + "".join(rf" {k}=(0|[1-9][0-9]*)" for k in FIELDS)
)


def marker(job, case, stderr):
    """Return a validated event or None. Never infer activation from timing."""
    mode = ARMS[job["arm"]]
    lines = [line for line in stderr.splitlines() if b"DIAGONAL342" in line]
    policy = case["policy"] if mode and job["block"] == 0 else "off"
    if policy == "off":
        require(not lines, "unexpected trace")
        return None
    if not lines and policy == "observe":
        return None
    require(len(lines) == 1, "marker count")
    m = TRACE.fullmatch(lines[0].decode("ascii"))
    require(m and m[1] == mode, "trace grammar or arm")
    event = dict(mode=mode, status=m[2])
    event.update(zip(FIELDS, map(int, m.groups()[2:]), strict=True))
    n = event["candidates"]
    require(event["arms"] <= 8 and event["rows"] <= n, "trace bounds")
    require(event["scc_bytes"] == (28 if mode == "packed" else 20) * n, "scc payload")
    if m[2] == "declined":
        require(policy == "pressure" and event["rows"] == 0, "unexpected decline")
        require(
            event["arms"] == case["stats"]["arms"] and n in (0, case["stats"]["candidates"]),
            "decline counters",
        )
        require(not n or event["count_seeks"] > 0, "decline without domain probes")
    else:
        if case["stats"]:
            require(all(event[k] == v for k, v in case["stats"].items()), "trace cardinality")
        if n:
            require(event["count_seeks"] == event["fill_seeks"] > 0, "domain probe count")
        else:
            require(
                event["fill_seeks"] == event["edge_seeks"] == event["order_seeks"] == 0, "unexpected probes"
            )
    return event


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
        event = marker(job, case, stderr)
        details["event"] = event
        if event and event["status"] == "accepted":
            require(
                event["scc_bytes"] + 8 * event["candidates"] <= memory_mib << 20,
                "array payload exceeds budget",
            )
    except ValueError as exc:
        details["trace_error"] = str(exc)
    good = verdict == "match" and status == "ok" and "trace_error" not in details
    pressure = case["policy"] == "pressure" and status == "memory_limit" and "trace_error" not in details
    return dict(verdict=verdict, admissible=good or pressure, correct=good, **details)
