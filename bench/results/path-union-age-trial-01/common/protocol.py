"""Frozen assignment, process policy and trace/response checks shared by capture and replay."""

from hashlib import file_digest
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import adversary
import nested
from binding import TRIAL, PAIR
from suite import prepare, check, wire, digest, require, unique
from accounting import ARMS as ARMS, marker as marker, compare_markers as compare_markers

HERE = Path(__file__).resolve().parent
APIS = {"ids": "wdbench-ids", "http": "triplelight"}
ROWS = 100_000
BYTES = 32 << 20

VERSION = "successor-376-v1"
PROFILE = {
    "stress": (PAIR + "UW", 1, 0, 40),
    "nested": (PAIR, 64, 8, 1320),
    "ordinary": (PAIR + "UW", 64, 8, 1624),
}
PINS = {
    "stress": (
        "0026f0d846aef9b3e4da0e85016b8264579d85c444f4b2aeaeb226ecd502e847",
        "fc0a3ac7346dda9e102babdf08958ee7e9401e779a5ef59204a35830c20c0250",
    ),
    "nested": (
        "30bd057a16e4d2de59fa78392ffb1fa4b18887e8aa1e68196713c5cd31b504bc",
        "aa88e1735a3c10c4f491527c8330dc7d9c4ff0b9e77379b304368829bd84859d",
    ),
    "ordinary": (
        "880944bbf75b1023204e906a214a1e7eeeb8bb4281315a1a035973e228cf8732",
        "d65e70786cace0c5879069ad01e20e965fa498cf72ee57eabe0a2491964e8d06",
    ),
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
        "adversary.py",
        "suite.py",
        "runner.py",
        "report.py",
        "tests.py",
        "study.py",
        "nested.py",
        "witness.py",
        "predictions.json",
        "binding.py",
        TRIAL + ".sha256",
        "G.sha256",
        "support/worker.py",
        "support/framed.py",
        "support/LICENSE",
        "README.md",
    ]
    return {name: sha(HERE / name) for name in listed}


def binaries(g, treatment):
    out = {}
    for label, base in zip(PAIR.lower(), (g, treatment), strict=True):
        out[label] = {}
        for api, program in APIS.items():
            path = (base / program).resolve(strict=True)
            require(path.is_file() and os.access(path, os.X_OK), f"not executable {path}")
            out[label][api] = dict(path=str(path), sha=sha(path))
    require(
        len({item["sha"] for builds in out.values() for item in builds.values()}) == 4,
        "identical executable assignments",
    )
    return out


def rows(arms):
    base = (0, 1) if len(arms) == 2 else (0, 1, 3, 2)
    for shift in range(4):
        row = "".join(arms[(i + shift) % len(arms)] for i in base)
        yield row
        yield row[::-1]


def schedule(cases, arms, blocks):
    jobs = []
    timed = sorted(
        (q for q, d in cases.items() if d["group"]), key=lambda q: digest((VERSION + ":" + q).encode())
    )
    for block, row in enumerate([arms, *list(rows(arms))[:blocks]]):
        if not block:
            order = sorted(cases)
        else:
            # Reverse every mirror pair. Each name has the same mean rank.
            b = (block - 1) // 2
            offset = (b * 2 + 1) % len(timed)
            order = timed[offset:] + timed[:offset]
            if block % 2 == 0:
                order.reverse()
        for api in APIS if block % 2 else reversed(APIS):
            for arm in row if api == "ids" else row[::-1]:
                jobs.append(
                    dict(name=f"{len(jobs) + 1:03d}", block=block, api=api, arm=arm, order=order)
                )
    return jobs


def calls(job):
    for p in ("first", "repeat") if job["block"] else ("diagnostic",):
        for name in job["order"]:
            yield (p, name)


def experiment(profile, bins):
    arms, memory, blocks, assigned = PROFILE[profile]
    config = dict(memory_mib=memory, blocks=blocks, cache_mib=32, threads=1, timeout=10)
    if profile == "stress":
        data, cases = adversary.prepare()
        adversary.verify(data)
    elif profile == "nested":
        data, cases = nested.prepare()
    else:
        data, cases = prepare(8)
    jobs = schedule(cases, arms, blocks)
    plan = dict(
        version=VERSION,
        profile=profile,
        arms=arms,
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
    require(
        plan["assigned"] == assigned and (plan["graph"], plan["cases"]) == PINS[profile],
        "fixture or schedule drift",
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
    plan, data, cases = experiment(saved["profile"], bins)
    require(wire(plan) == raw, "version, assignment, kit or pin drift")
    require(
        (folder / "graph.nt").read_bytes() == data
        and (folder / "cases.json").read_bytes() == wire(cases),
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
    cli = plan["binaries"]["g"]["http"]["path"]
    store = str(output / "store")
    if step == "build":
        return [
            cli,
            "build-disk",
            str(graph),
            store,
            "--parallel-load=1",
            "--build-external",
            "--orders=4",
        ]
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
    path = plan["binaries"]["g" if job["arm"] in ("G", "U") else TRIAL.lower()][api]["path"]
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
