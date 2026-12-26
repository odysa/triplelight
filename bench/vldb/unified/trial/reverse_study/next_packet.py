#!/usr/bin/env python3
r"""Cross separately built readers on the registered 697 + 58 relation requests.

    python3 next_packet.py run OUT --spo ROWS --trial A_BIN --succinct D_BIN \
        --hybrid H_BIN --radical F_BIN --starts 2 --seconds 600 --scan-seconds 180
    python3 next_packet.py pack OUT RECEIPTS.json.gz
    python3 next_packet.py audit RECEIPTS.json.gz --sha256 PAYLOAD_SHA --tables NEWDIR

For a subset use e.g. --arms A D-next and supply only --trial and --succinct.
Proof and timing use separate processes. First and warm are successive passes
in one process. Page cache is unknown throughout. One start is a pilot.
"""

import argparse
from collections import Counter
import gzip
from hashlib import sha256
import json
from pathlib import Path
import platform
import time

import full_packet as full
import full_tables
import next_production as prod
import next_tables
import panel
from panel import require
import receipts as r

SCHEMA = "next-projection-v1"
DEFAULT = ("A", "D-next", "H-bricks", "F-shift")
WORKERS = {
    "A": "trial",
    **dict.fromkeys(prod.OPTIONS, "trial"),
    "D-fixed": "trial",
    "D-next": "succinct",
    "H-bricks": "hybrid",
    "H-pure": "hybrid",
    "F-shift": "radical",
    "F-shift-flat": "radical",
    "F-shift-literal": "radical",
    "F-shift-scalar": "radical",
}


def recipe(arm):
    if arm in prod.OPTIONS:
        return prod.recipe(arm)
    if WORKERS[arm] == "trial":
        return list(panel.recipe(arm))
    if WORKERS[arm] == "hybrid":
        return ["H-bricks", dict(TL_BRICKS_BP="0" if arm == "H-pure" else "400", TL_BRICKS_REVERSE_WEIGHT="1")]
    return [arm, {}]


def workers(arms):
    require(
        isinstance(arms, list) and len(arms) >= 2 and arms[0] == "A"
        and len(set(arms)) == len(arms) and set(arms) <= WORKERS.keys(),
        "A then distinct registered candidates",
    )
    require(prod.RESERVE not in arms or prod.ZERO in arms, "reserve requires C-shared-zero")
    return sorted({WORKERS[arm] for arm in arms})


def jobs(plan):
    arms = plan["arms"]
    for trial in range(plan["trials"]):
        for slot, arm in enumerate(arms[::-1] if trial % 2 else arms):
            yield trial, slot, arm


def job_name(job):
    trial, position, arm = job
    return f"{trial}-{position}-{arm}"


def requests(plan):
    return {name: sha256(body).hexdigest() for name, body in full.inputs(plan)}


def plan_sha(plan):
    return sha256(r.encode(plan)).hexdigest()


def check_plan(plan):
    require(plan["schema"] == SCHEMA and plan["archive"] == r.scale_capture.PUBLIC, "archive binding")
    require(plan["source"] == r.archived()[0], "expected exact 100M SPO projection")
    r.signature(plan["source"])
    require(
        r.SHA.fullmatch(plan["boot"]) and plan["page_cache"] == "unknown"
        and all(isinstance(plan[k], str) and plan[k].strip() for k in ("platform", "machine")),
        "host",
    )
    require(r.integer(plan["trials"]) and plan["trials"] in (1, 2, 4), "starts")
    require(all(r.integer(plan[k]) and plan[k] > 0 for k in ("seconds", "scan_seconds")), "budget")
    require(set(workers(plan["arms"])) == plan["binaries"].keys(), "binary inventory")
    for binary in plan["binaries"].values():
        r.signature(binary)
    require(plan["options"] == {a: recipe(a) for a in plan["arms"]}, "physical recipes")
    require(plan["requests"] == requests(plan), "request inventory")


def check_shift(build, head):
    """The transpose is rebuilt on every open. Keep its clocks and allocation separate."""
    grammar = build["grammar"]
    require(
        head["grammar"] == grammar and all(r.integer(value) for value in grammar.values())
        and grammar["edges"] == build["input_rows"]
        and grammar["owner_payload_bytes"] <= build["size"]["payload"]
        and grammar["owner_navigation_bytes"] <= build["size"]["navigation"],
        "owner grammar accounting",
    )
    require(
        all(r.integer(head[k]) for k in ("decoded_ns", "transpose_ns", "resident_bytes", "resident_extra_bytes"))
        and head["decoded_ns"] + head["transpose_ns"] <= head["open_ns"]
        and head["resident_extra_bytes"] <= head["resident_bytes"],
        "resident reconstruction",
    )


def phases(plan, job, start):
    """Same projection and answer checks as full_packet, with per-worker input bindings."""
    require(start["plan_sha256"] == plan_sha(plan), "registration changed")
    require(start["binary"] == plan["binaries"][WORKERS[job[2]]], "worker changed")
    r.signature(start["binary"])
    size, checked = full.check_result(plan, job, start)
    for scope, item in checked.items():
        raw = start if scope == "target" else start["scans"]
        for phase in ("proof", "time"):
            if phase not in raw:
                continue
            digest = plan["requests"][item["name"] + "-" + phase + ".json"]
            require(raw[phase]["request_sha256"] == digest, "wrong request stream")
            if raw[phase]["log"] and job[2].startswith("F-shift"):
                check_shift(start["build"]["log"][0], raw[phase]["log"][0])
    return size, checked


def execute(args, plan, job):
    trial, position, arm = job
    binary = getattr(args, WORKERS[arm]).resolve(strict=True)
    reader, options = plan["options"][arm]
    folder = args.out / "runs" / job_name(job)
    folder.mkdir()
    image = folder / "image"
    path = folder / "result.json"
    start = dict(
        trial=trial, slot=position, arm=arm, boot=panel.boot(), plan_sha256=plan_sha(plan),
        binary=panel.resources.identity(binary), scans={}, start_ns=time.monotonic_ns(),
    )
    require(start["boot"] == plan["boot"], "boot changed")
    require(start["binary"] == plan["binaries"][WORKERS[arm]], "worker changed")
    print(*job, "building", flush=True)
    start["build"] = panel.capture(
        folder / "build", [binary, reader, "build", args.spo, image], options, plan["seconds"], build=True
    )
    panel.save(path, start)
    status = start["build"]["resources"]["status"]
    if prod.enabled(plan, arm):
        start["physical"] = prod.capture(folder, arm, status == "ok")
    print(*job, "build", status, flush=True)
    if status == "ok":
        start["image"] = panel.resources.identity(image)
        for scope, name, limit in full.packets(plan, trial):
            raw = start if scope == "target" else start["scans"]
            place = folder if scope == "target" else folder / "scans"
            for phase in ("proof", "time"):
                query = args.out / "queries" / f"{name}-{phase}.json"
                digest = panel.resources.identity(query)["sha256"]
                require(digest == plan["requests"][query.name], "request changed before launch")
                flags = {
                    k: v for k, v in options.items()
                    if not k.startswith("TL_POS_") and (phase == "proof" or not k.startswith("TRIPLELIGHT_TRACE_"))
                }
                raw[phase] = panel.capture(place / phase, [binary, reader, phase, image, query], flags, limit)
                raw[phase]["request_sha256"] = digest
                panel.save(path, start)
                status = raw[phase]["resources"]["status"]
                counts = Counter(panel.verdicts(raw, phase, full.packet(name)["gold"]))
                print(*job, scope, phase, status, dict(counts), flush=True)
                if status != "ok" or set(counts) != {"completed"}:
                    break
        require(panel.resources.identity(image) == start["image"], "changed query image")
    start["end_ns"] = time.monotonic_ns()
    panel.save(path, start)
    size, checked = phases(plan, job, start)
    if prod.enabled(plan, arm):
        prod.validate(start, size)
    if not args.keep_images and all(item["status"] == "ok" for item in checked.values()):
        image.unlink()


def run(args):
    required = workers(args.arms)
    for name in required:
        require(getattr(args, name) is not None, "missing --" + name)

    def pins():
        return dict(
            boot=panel.boot(),
            binaries={name: panel.resources.identity(getattr(args, name)) for name in required},
            source=panel.resources.identity(args.spo),
        )

    before = pins()
    plan = dict(
        before, schema=SCHEMA, archive=r.scale_capture.PUBLIC, page_cache="unknown",
        platform=platform.system(), machine=platform.machine(), arms=args.arms,
        options={a: recipe(a) for a in args.arms},
        trials=args.starts, seconds=args.seconds, scan_seconds=args.scan_seconds,
    )
    plan["requests"] = requests(plan)
    check_plan(plan)
    args.out.mkdir()
    panel.save(args.out / "plan.json", plan)
    print("plan_sha256", plan_sha(plan), flush=True)
    (args.out / "runs").mkdir()
    (args.out / "queries").mkdir()
    for name, body in full.inputs(plan):
        (args.out / "queries" / name).write_bytes(body)
    for job in jobs(plan):
        execute(args, plan, job)
    after = pins()
    panel.save(args.out / "end.json", dict(after, plan_sha256=plan_sha(plan)))
    require(after == before, "input, boot or executable changed")


def collect(out):
    plan = r.decode((out / "plan.json").read_bytes())
    check_plan(plan)
    queries, runs = out / "queries", out / "runs"
    require({p.name for p in queries.iterdir()} == plan["requests"].keys(), "request inventory")
    for name, body in full.inputs(plan):
        require((queries / name).read_bytes() == body, "changed requests")
    names = [job_name(job) for job in jobs(plan)]
    require({p.name for p in runs.iterdir()} == set(names), "run inventory")
    starts = []
    for name in names:
        folder = runs / name
        start = r.decode((folder / "result.json").read_bytes())
        for place, raw, expected in (
            (folder, start, r.PHASES),
            (folder / "scans", start["scans"], ("proof", "time")),
        ):
            for phase in expected:
                require((place / phase).exists() == (phase in raw), "unrecorded phase")
                if phase in raw:
                    r.check_capture(place / phase, raw[phase])
        image = folder / "image"
        if "image" in start and image.exists():
            require(panel.resources.identity(image) == start["image"], "retained image")
        if prod.enabled(plan, start["arm"]):
            prod.verify_files(folder, start)
        starts.append(start)
    return dict(plan=plan, starts=starts, end=r.decode((out / "end.json").read_bytes()))


def audit(doc, expected_plan=None):
    plan = doc["plan"]
    check_plan(plan)
    digest = plan_sha(plan)
    require(expected_plan is None or digest == expected_plan, "different registered plan")
    pins = {k: plan[k] for k in ("boot", "source", "binaries")}
    require(doc["end"] == dict(pins, plan_sha256=digest), "end binding")
    schedule = list(jobs(plan))
    require(len(doc["starts"]) == len(schedule), "missing starts")
    checked, images = [], {}
    end = 0
    for job, start in zip(schedule, doc["starts"], strict=True):
        require(start["start_ns"] >= end, "overlapping starts")
        end = start["end_ns"]
        size, results = phases(plan, job, start)
        if size:
            group = "F-shift" if job[2] == "F-shift-scalar" else job[2]
            identity = (size, start["image"])
            require(images.setdefault(group, identity) == identity, "unstable image")
        checked.append((start, size, results))
    production = prod.audit(plan, checked)
    result = next_tables.report(plan, checked, digest)
    if production:
        result["production"] = production
        result["summary"]["activation"] = Counter(row["activation"] for row in production)
        result["summary"]["sharing"] = Counter(row["sharing"] for row in production)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    actions = parser.add_subparsers(required=True, dest="action")
    launch = actions.add_parser("run")
    launch.add_argument("out", type=Path)
    launch.add_argument("--spo", required=True, type=Path)
    launch.add_argument("--arms", choices=tuple(WORKERS), nargs="+", default=list(DEFAULT))
    for name in sorted(set(WORKERS.values())):
        launch.add_argument("--" + name, type=Path, required=name == "trial")
    launch.add_argument("--starts", choices=(1, 2, 4), type=int, default=2)
    launch.add_argument("--seconds", type=int, default=600)
    launch.add_argument("--scan-seconds", type=int, default=180)
    launch.add_argument("--keep-images", action="store_true")
    for action in ("pack", "audit"):
        replay = actions.add_parser(action)
        if action == "pack":
            replay.add_argument("out", type=Path)
        else:
            replay.add_argument("--sha256")
        replay.add_argument("archive", type=Path)
        replay.add_argument("--plan-sha256")
        replay.add_argument("--tables", type=Path)
    args = parser.parse_args()
    if args.action == "run":
        return run(args)
    if args.action == "pack":
        doc = collect(args.out)
        payload = r.encode(doc)
    else:
        payload = gzip.decompress(args.archive.read_bytes())
        if args.sha256 is not None:
            require(sha256(payload).hexdigest() == args.sha256, "receipt hash")
        doc = r.decode(payload)
        require(r.encode(doc) == payload, "noncanonical receipts")
    report = audit(doc, args.plan_sha256)
    if args.action == "pack":
        with args.archive.open("xb") as stream:
            stream.write(gzip.compress(payload, mtime=0))
    report["summary"]["payload_sha256"] = sha256(payload).hexdigest()
    if args.tables:
        full_tables.write(args.tables, report)
    print(json.dumps(report["summary"], indent=2))


if __name__ == "__main__":
    main()
