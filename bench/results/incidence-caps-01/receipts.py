"""Check pinned source chains and project the two historical campaigns."""

from collections import Counter
import csv
import gzip
from hashlib import sha256
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "evidence"
FINAL = "b68678baf883ee11a5552ad5a9b16e1b07f3ec4507144f8a793a4af6582b0a35"
PREVIOUS = "0c64a17f51f2c4aaf2c5ecac2da5a40581d224df800aa0d0e1ae17cb98c47a52"
INDEX = "bba1e70e6c93b297d206327c6a8d704a1e13d31252451a3d087a6a50f519a7c0"
KIT = "6852e753811dfe0a5407c6eb74647ffe7bccda6824f1c4a2f689277a22667c24"
ARMS = ("ids-v5", "ids-seg", "http-seg", "http-v5")
N = 2658


def check(ok, why):
    if not ok:
        raise ValueError(why)


def stable(obj):
    return (json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()


def pinned(path, digest):
    check(
        not path.is_symlink() and path.is_file() and path.stat().st_size < 4 << 20,
        "regular small file required",
    )
    raw = path.read_bytes()
    check(sha256(raw).hexdigest() == digest, "changed source commitment")
    return raw


def prior(wd):
    folder = wd / "evidence"
    pins = json.loads(pinned(folder / "index.json", INDEX))

    def source(name):
        return pinned(folder / name, pins[name])

    refs = list(csv.DictReader(source("eligibility.csv").decode().splitlines()))
    meta, rows = (
        json.loads(gzip.decompress(source(k + ".json.gz"))) for k in ("campaign", "observations")
    )
    check(
        meta["final"] == PREVIOUS and pins["eligibility.csv"] == meta["design"]["eligibility"],
        "prior link",
    )
    check(len(refs) == N and len(rows) == len(meta["sweeps"]) == 4, "prior dimensions")
    check(
        Counter(q["authority"] for q in refs)
        == {"hdt": 16, "v3": 1249, "none": 1392, "hdt_refusal": 1},
        "reference census",
    )
    for i, q in enumerate(refs, 1):
        check(
            int(q["position"]) == i and q["eligible"] == "0" and q["reason"] == "no_slice_limit",
            "prior roster",
        )
    targets = pinned(
        folder / "targets.tsv", "31076db79a1884ef920083a90e0adc09301b9fb8c4f4495be8a25bcee40455ee"
    )
    for t in csv.DictReader(targets.decode().splitlines(), delimiter="\t"):
        ref = refs[int(t["position"]) - 1]
        check((ref["case"], ref["authority"]) == (t["case"], t["authority"]), "reference identity")
        if t["reference_rows"] != "-":
            ref["shape"] = (int(t["reference_rows"]), int(t["expected_blanks"]))
    return meta, rows, refs


def chain_seal(raw, final, job, previous):
    seal = json.loads(raw)
    check(
        seal["previous"] == previous and seal["plan"] == final["plan"] and seal["job"] == job,
        "broken chain",
    )
    check(seal["written"] == seal["assigned"] == N and seal["torn"] == 0, "torn ledger")
    return seal


def load_caps():
    final = json.loads(pinned(DATA / "final.json", FINAL))
    design = json.loads(
        pinned(
            DATA / "design.json", "ed4d9d799ae3b1f49d4f59ffdd0fa9a384c43ed22166d783a52f96d285f604c5"
        )
    )
    workers = json.loads((DATA / "workers.json").read_bytes())
    with gzip.open(DATA / "observations.json.gz") as source:
        rows = json.loads(source.read(8 << 20))
        check(not source.read(1), "oversized projection")
    check(final["post_hash"] is True and len(rows) == len(final["sweeps"]) == 4, "caps dimensions")
    check(len(workers) == 4 and design["kit"] == KIT, "caps inputs")
    previous = final["plan"]
    records = []
    for i, (job, digest, worker) in enumerate(
        zip(design["jobs"], final["sweeps"], workers, strict=True)
    ):
        seal = chain_seal(pinned(DATA / f"seal{i}.json", digest), final, job, previous)
        previous = digest
        records.append(dict(seal, segments=worker["segments"], before=worker["before"]))
    return dict(design=design, sweeps=records), rows


def sample(row, job, ref, answers):
    check(
        (row["job"], row["position"], row["case"], row["query_sha256"])
        == (job["key"], int(ref["position"]), ref["case"], ref["query_sha256"]),
        "input drift",
    )
    label = count = None
    if row["status"] == "ok":
        count, digest = row["typed"]
        check(re.fullmatch("[0-9a-f]{64}", digest), "typed signature")
        label = answers.setdefault((count, digest, row.get("blank_nodes", 0)), len(answers))
    else:
        check("typed" not in row, "partial answer")
    fixed = ("position", "case", "status", "issued", "primary", "secondary")
    optional = (
        "start",
        "call_ns",
        "wall_ns",
        "bytes",
        "http_status",
        "observed_rows",
        "blank_nodes",
        "minimum_rows",
        "minimum_bytes",
    )
    out = {k: row[k] for k in fixed + optional if k in row}
    for k in ("guard", "worker_exit", "reason", "wire_status"):
        out[k] = row.get(k)
    return dict(
        out,
        sweep=job["index"],
        aborted=row.get("aborted", False),
        delivery_unknown=row.get("delivery_unknown", False),
        rows=count,
        answer=label,
        native_ns=row.get(job["mode"] + "_ns"),
        reported_rows=row.get("id_rows"),
        memory=row.get("memory", {}),
    )


def launch_controls(event, plan, job, caps):
    mode, layout = job["mode"], job["layout"]
    args, env = event["argv"], event["env"]
    check(
        env["RAYON_NUM_THREADS"] == "1"
        and "TL_FACTOR_PAGE" not in env
        and env.get("TL_SEGMENT_STORE") == ("1" if layout == "seg" else None),
        "worker switches",
    )
    limit = plan["design"]["limits"]["address_bytes"]
    expected = [
        plan["prlimit"],
        f"--as={limit}:{limit}",
        "--core=0:0",
        "--",
        plan["programs"][mode],
    ]
    store = plan["stores"][layout]
    if mode == "ids":
        expected.extend([store, "1024", "60", "1024", "100000", "33554432"])
        if caps:
            expected.append("--bounded-v1")
    else:
        check(0 < int(args[7]) < 65536, "port")
        expected.extend(
            [
                "serve",
                store,
                args[7],
                "--disk",
                "--no-stats",
                "--cache-mb=1024",
                "--query-memory-mb=1024",
                "--query-timeout=60",
            ]
        )
        if caps:
            expected.append("--select-cap=100000,33554432")
    check(expected == args, "launch parameters")


def project_workers(events, files, caps, plan, job):
    workers = []
    check(len(events) % 3 == 0, "worker event count")
    for p in range(0, len(events), 3):
        launch, ready, stop = events[p : p + 3]
        launch_controls(launch, plan, job, caps)
        i = p // 3 + 1
        check(
            [r["event"] for r in (launch, ready, stop)] == ["launch", "ready", "stop"],
            "event order",
        )
        check(
            all(r["start"] == i and r["begin"] == stop["begin"] for r in (launch, ready, stop)),
            "worker order",
        )
        keys = (
            "start",
            "as_limit",
            "child",
            "exit",
            "reason",
            "observations",
            "sweep_rss_peak",
            "scratch_peak",
            "ready_memory",
            "last_memory",
        )
        worker = {k: stop[k] for k in keys}
        worker.update(
            ready=True,
            closed=True,
            startup_ns=ready["ready"] - ready["begin"],
            lifetime_ns=stop["end"] - stop["begin"],
            guard=stop.get("guard"),
        )
        check(
            ready["ready_memory"] == stop["ready_memory"] and ready["ready"] == stop["ready"],
            "readiness",
        )
        if caps:
            failures = [
                int(g[1])
                for line in files[f"stderr/{i:05}.log"].splitlines()
                if (g := re.fullmatch(rb"memory allocation of ([0-9]+) bytes failed", line))
            ]
            if worker["guard"]:
                check(
                    stop["monitor_error"] == "PermissionError(13, 'Permission denied')",
                    "guard diagnostic",
                )
            worker.update(monitor=stop["monitor"], allocation_failures=failures)
        workers.append(worker)
    return workers


def holder(folder, digest, refs, answers):
    """Only pinned historical small files. No execution of source or engine."""
    caps = digest == FINAL
    raw = pinned(folder / "final.json", digest)
    final = json.loads(raw)
    plan = json.loads(pinned(folder / "plan.json", final["plan"]))
    previous = final["plan"]
    sweeps = []
    runs = []
    released = {"final.json": raw, "design.json": stable(plan["design"])}
    check(final["post_hash"] is True and len(final["sweeps"]) == 4, "campaign closure")
    for i, (job, h) in enumerate(zip(plan["design"]["jobs"], final["sweeps"], strict=True)):
        check(job["key"] == f"{i:02}-{ARMS[i]}-off", "job order")
        base = folder / job["key"]
        check(
            not base.is_symlink() and not (base / "stderr").is_symlink(), "unsafe source directory"
        )
        raw = pinned(base / "seal.json", h)
        released[f"seal{i}.json"] = raw
        seal = chain_seal(raw, final, job, previous)
        previous = h
        names = {"start.json", "samples.jsonl", "segments.jsonl"}
        names.update(f"stderr/{n:05}.log" for n in range(1, seal["starts"] + 1))
        check(names == set(seal["files"]), "sealed files")
        files = {k: pinned(base / k, seal["files"][k]) for k in names}
        start = json.loads(files["start.json"])
        check(
            start["host"] == plan["host"]
            and start["job"] == job
            and start["plan"] == final["plan"],
            "startup drift",
        )
        workers = project_workers(
            list(map(json.loads, files["segments.jsonl"].splitlines())), files, caps, plan, job
        )
        rows = [
            sample(json.loads(line), job, q, group)
            for line, q, group in zip(
                files["samples.jsonl"].splitlines(), refs, answers, strict=True
            )
        ]
        check(sum(r["issued"] for r in rows) == seal["issued"], "issued")
        for k in ("primary", "secondary", "status"):
            check(Counter(r[k] for r in rows) == seal[k], "outcome")
        common = ("torn", "elapsed_ns", "written", "starts", "after", "child", "outcome")
        sweeps.append(
            dict(
                {k: seal[k] for k in common},
                segments=workers,
                seal=h,
                before=start["cache"],
                scratch_peak=max(s["scratch_peak"] for s in workers),
            )
        )
        runs.append(rows)
    released["workers.json"] = stable(
        [dict(before=s["before"], segments=s["segments"]) for s in sweeps]
    )
    return plan, sweeps, runs, released


def check_holders(current, previous, baseline, old, refs):
    # Share the equality dictionary across both runs. This checks the bridge
    # between two publications whose original answer labels were local.
    answers = [{} for _ in refs]
    oldplan, oldworkers, history, _ = holder(previous, PREVIOUS, refs, answers)
    check(
        oldplan["design"] == baseline["design"] and oldworkers == baseline["sweeps"],
        "prior metadata",
    )
    check(history == old, "prior public projection")
    capplan, _, rows, files = holder(current, FINAL, refs, answers)
    check(capplan["host"] == oldplan["host"], "recorded host/boot fields")
    for name, buf in files.items():
        check((DATA / name).read_bytes() == buf, "changed caps evidence")
    check(
        stable(rows) == gzip.decompress((DATA / "observations.json.gz").read_bytes()),
        "answer bridge or projection",
    )
