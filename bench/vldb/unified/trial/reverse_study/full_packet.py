#!/usr/bin/env python3
"""Replay frozen relation operations on the exact 100M systematic SPO projection.

    python3 full_packet.py run OUT --binary BIN --spo ROWS --starts 2 --seconds 600
    python3 full_packet.py pack OUT RECEIPTS.json.gz
    python3 full_packet.py audit RECEIPTS.json.gz --sha256 PAYLOAD_SHA --tables NEWDIR

Add --scans --scan-seconds 180 to run the separate 58-request complement
on each image, independently of the 697-request packet's outcome. Each limit
applies per process. The two timed passes share one open image. No page state
is asserted. The archived ID operations do not measure SPARQL execution.
"""

import argparse
from collections import Counter
from functools import cache
import gzip
from hashlib import sha256
import json
from pathlib import Path
import platform
import time

import panel
from panel import require
import receipts as r
import full_tables

SCHEMA = "reverse-projection-v1"
ARMS = ["A", "D-fixed", "D-lists", "D-lists-stride"]
TIERED = ["A", "D-fixed", "D-lists", "D-tier", "D-tier-meet"]


@cache
def packet(name):
    """Load the pinned oracle, restoring original slot labels in the mirrored scan packet."""
    files = r.archive_files()
    target = name == "target"
    folder = "result/packet" if target else "result/scans/" + name[-1]
    queries = r.decode(files[folder + "/queries.json"])
    gold = r.decode(files[folder + "/expected.json"])
    require(len(gold) == len(queries) == (697 if target else 58), "packet size")
    for i, (query, ref) in enumerate(zip(queries, gold, strict=True)):
        require(list(query) == [ref["op"]] and ref["slot"] == i, "packet order")
        ref["label"] = str(len(gold) - 1 - i if name == "scans-1" else i)
    if name == "scans-1":
        normal = packet("scans-0")
        require(
            queries == normal["queries"][::-1]
            and gold == [dict(row, slot=i) for i, row in enumerate(normal["gold"][::-1])],
            "broad packet reversal",
        )
    return dict(queries=queries, gold=gold)


def packets(plan, trial):
    yield "target", "target", plan["seconds"]
    if plan["scan_seconds"] is not None:
        yield "scans", f"scans-{trial % 2}", plan["scan_seconds"]


def inputs(plan):
    seen = set()
    for trial in range(plan["trials"]):
        for _, name, _ in packets(plan, trial):
            if name not in seen:
                seen.add(name)
                queries = packet(name)["queries"]
                yield name + "-proof.json", r.encode(queries)
                yield name + "-time.json", r.encode(queries * 2)


def check_plan(plan):
    require(plan["schema"] == SCHEMA and plan["archive"] == r.scale_capture.PUBLIC, "archive binding")
    require(plan["source"] == r.archived()[0], "expected exact 100M SPO projection")
    r.signature(plan["source"])
    r.signature(plan["binary"])
    require(
        r.SHA.fullmatch(plan["boot"])
        and all(isinstance(plan[k], str) and plan[k] for k in ("platform", "machine")),
        "host",
    )
    require(
        plan["arms"] in (ARMS, TIERED)
        and plan["options"] == {a: list(panel.recipe(a)) for a in plan["arms"]},
        "physical recipes",
    )
    require(r.integer(plan["trials"]) and plan["trials"] in (1, 2, 4), "starts")
    require(r.integer(plan["seconds"]) and plan["seconds"] > 0, "budget")
    scan = plan["scan_seconds"]
    require(scan is None or (r.integer(scan) and scan > 0), "scan budget")


def check_result(plan, job, start):
    """Independently compare every flushed answer to its immutable oracle entry."""
    checked = {}
    elapsed = start["build"]["resources"]["wall_ns"]
    require(("scans" in start) == (plan["scan_seconds"] is not None), "scan registration")
    common = {k: v for k, v in start.items() if k not in ("proof", "time", "scans")}
    for scope, name, _ in packets(plan, job[0]):
        raw = start if scope == "target" else start["scans"]
        if scope == "scans":
            require(raw.keys() <= {"proof", "time"}, "unexpected scan stage")
        data = {**plan, **packet(name)}
        record = {**common, **raw}
        gold = data["gold"]
        folds = {g["sha256"]: g["fold"] for g in gold}
        size, verdicts, outcome = r.check_start(record, data, job, folds, False)
        for phase, states in verdicts.items():
            if phase not in raw:
                continue
            elapsed += raw[phase]["resources"]["wall_ns"]
            keys = ("rows", "scalar", "fold", "sha256") if phase == "proof" else ("rows", "scalar", "fold")
            for i, row in enumerate(raw[phase]["log"][1:]):
                ref = gold[i % len(gold)]
                match = all(row[k] == ref[k] for k in keys)
                require(states[i] == ("completed" if match else "wrong"), "oracle disagreement")
        checked[scope] = dict(name=name, status=outcome, verdicts=verdicts)
    require(start["end_ns"] - start["start_ns"] >= elapsed, "overlapping processes")
    return size, checked


def execute(args, plan, job):
    trial, slot, arm = job
    folder = args.out / "runs" / f"{trial}-{slot}-{arm}"
    folder.mkdir()
    image = folder / "image"
    path = folder / "result.json"
    reader, options = panel.recipe(arm)
    start = dict(boot=panel.boot(), trial=trial, slot=slot, arm=arm, start_ns=time.monotonic_ns())
    require(start["boot"] == plan["boot"], "boot changed")
    if args.scans:
        start["scans"] = {}
    print(trial, slot, arm, "building", flush=True)
    start["build"] = panel.capture(
        folder / "build", [args.binary, reader, "build", args.spo, image], options, args.seconds, build=True
    )
    panel.save(path, start)
    build_status = start["build"]["resources"]["status"]
    print(trial, slot, arm, "build", build_status, flush=True)
    if build_status == "ok":
        start["image"] = panel.resources.identity(image)
        for scope, name, limit in packets(plan, trial):
            raw = start if scope == "target" else start["scans"]
            place = folder if scope == "target" else folder / "scans"
            for phase in ("proof", "time"):
                requests = args.out / "queries" / f"{name}-{phase}.json"
                flags = (
                    options
                    if phase == "proof"
                    else {k: v for k, v in options.items() if not k.startswith("TRIPLELIGHT_TRACE_")}
                )
                raw[phase] = panel.capture(
                    place / phase, [args.binary, reader, phase, image, requests], flags, limit
                )
                panel.save(path, start)
                verdicts = Counter(panel.verdicts(raw, phase, packet(name)["gold"]))
                status = raw[phase]["resources"]["status"]
                print(trial, slot, arm, scope, phase, status, dict(verdicts), flush=True)
                if status != "ok" or set(verdicts) != {"completed"}:
                    break
        require(panel.resources.identity(image) == start["image"], "changed query image")
    start["end_ns"] = time.monotonic_ns()
    panel.save(path, start)
    _, checked = check_result(plan, job, start)
    if not args.keep_images and all(item["status"] == "ok" for item in checked.values()):
        image.unlink()


def run(args):
    def pins():
        return dict(
            boot=panel.boot(),
            source=panel.resources.identity(args.spo),
            binary=panel.resources.identity(args.binary),
        )

    before = pins()
    arms = TIERED if getattr(args, "tiered", False) else ARMS
    plan = dict(
        before,
        schema=SCHEMA,
        archive=r.scale_capture.PUBLIC,
        platform=platform.system(),
        machine=platform.machine(),
        arms=arms,
        trials=args.starts,
        seconds=args.seconds,
        scan_seconds=args.scan_seconds if args.scans else None,
        options={a: list(panel.recipe(a)) for a in arms},
    )
    check_plan(plan)
    args.out.mkdir()
    panel.save(args.out / "plan.json", plan)
    (args.out / "runs").mkdir()
    (args.out / "queries").mkdir()
    for name, body in inputs(plan):
        (args.out / "queries" / name).write_bytes(body)
    for job in r.schedule(plan):
        execute(args, plan, job)
    after = pins()
    panel.save(args.out / "end.json", after)
    require(after == before, "input, boot or executable changed")


def collect(out):
    plan = r.decode((out / "plan.json").read_bytes())
    check_plan(plan)
    files = dict(inputs(plan))
    require({p.name for p in (out / "queries").iterdir()} == files.keys(), "request inventory")
    for name, body in files.items():
        require((out / "queries" / name).read_bytes() == body, "changed requests")
    runs = out / "runs"
    names = [f"{t}-{i}-{a}" for t, i, a in r.schedule(plan)]
    require({p.name for p in runs.iterdir()} == set(names), "run inventory")
    starts = []
    for name in names:
        folder = runs / name
        start = r.decode((folder / "result.json").read_bytes())
        for scope in ("target", "scans"):
            raw = start if scope == "target" else start.get("scans", {})
            path = folder if scope == "target" else folder / "scans"
            for phase in r.PHASES if scope == "target" else ("proof", "time"):
                require((phase in raw) == (path / phase).exists(), "unrecorded phase")
                if phase in raw:
                    r.check_capture(path / phase, raw[phase])
        if "image" in start and (folder / "image").exists():
            require(panel.resources.identity(folder / "image") == start["image"], "retained image")
        starts.append(start)
    return dict(plan=plan, starts=starts, end=r.decode((out / "end.json").read_bytes()))


def audit(doc):
    plan = doc["plan"]
    check_plan(plan)
    require(doc["end"] == {k: plan[k] for k in ("boot", "source", "binary")}, "end binding")
    jobs = list(r.schedule(plan))
    require(len(jobs) == len(doc["starts"]), "missing starts")
    images, checked = {}, []
    end = 0
    for job, start in zip(jobs, doc["starts"], strict=True):
        require(start["start_ns"] >= end, "overlapping starts")
        end = start["end_ns"]
        size, phases = check_result(plan, job, start)
        if size:
            value = (size, start["image"])
            require(images.setdefault(job[2], value) == value, "unstable image")
        checked.append((start, size, phases))
    r.budget(images)
    if plan["arms"] == TIERED:
        if {"D-tier", "D-tier-meet"} <= images.keys():
            require(images["D-tier"] == images["D-tier-meet"], "different join-control images")
        directories = {}
        for start, _, _ in checked:
            arm = start["arm"]
            if arm not in TIERED[2:]:
                continue
            for scope in (start, start.get("scans", {})):
                log = scope.get("proof", {}).get("log", [])
                if len(log) > 1:
                    entries = log[1]["extra"]["lists"]
                    name = "coarse" if arm == "D-lists" else "tiered"
                    require(directories.setdefault(name, entries) == entries, "unstable admission")
        if len(directories) == 2:
            selected = {tuple(v["po"]): v for v in directories["tiered"]}
            require(all(selected.get(tuple(v["po"])) == v for v in directories["coarse"]),
                    "lost coarse admission")
    base = images["D-fixed"][0]["total"] if "D-fixed" in images else None
    return full_tables.report(plan, checked, base, packet)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = p.add_subparsers(required=True, dest="action")
    launch = commands.add_parser("run")
    launch.add_argument("out", type=Path)
    launch.add_argument("--binary", required=True, type=Path)
    launch.add_argument("--spo", required=True, type=Path)
    launch.add_argument("--starts", choices=(1, 2, 4), type=int, default=2)
    launch.add_argument("--seconds", type=int, default=600)
    launch.add_argument("--scans", action="store_true")
    launch.add_argument("--keep-images", action="store_true", help="retain successful images for separate checks")
    launch.add_argument("--tiered", action="store_true", help="register the finer admission and join controls")
    launch.add_argument("--scan-seconds", type=int, default=180)
    pack = commands.add_parser("pack")
    pack.add_argument("out", type=Path)
    pack.add_argument("archive", type=Path)
    replay = commands.add_parser("audit")
    replay.add_argument("archive", type=Path)
    replay.add_argument("--tables", type=Path)
    replay.add_argument("--sha256")
    args = p.parse_args()
    if args.action == "run":
        return run(args)
    if args.action == "pack":
        doc = collect(args.out)
        payload = r.encode(doc)
        report = audit(doc)
        with args.archive.open("xb") as stream:
            stream.write(gzip.compress(payload, mtime=0))
    else:
        payload = gzip.decompress(args.archive.read_bytes())
        if args.sha256:
            require(sha256(payload).hexdigest() == args.sha256, "receipt hash")
        doc = r.decode(payload)
        require(r.encode(doc) == payload, "noncanonical receipts")
        report = audit(doc)
        if args.tables:
            full_tables.write(args.tables, report)
    print(json.dumps(dict(payload_sha256=sha256(payload).hexdigest(), **report["summary"]), indent=2))


if __name__ == "__main__":
    main()
