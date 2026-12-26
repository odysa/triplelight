"""Run a new registered schedule against verified images on this host."""

import argparse
import gzip
import json
import platform
import struct
import sys
from hashlib import sha256
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import replay
from controls import alias_control, hub_control
from replay import canonical, digest, require

from bench.vldb.unified.trial.resources import run

ROOT = Path(__file__).resolve().parents[3]

NAMES = {"immediate": "I", "guarded": "G"}


def sha(file):
    h = sha256()
    with file.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def save(file, value):
    with file.open("xb") as out:
        out.write(canonical(value))


def inputs(registry, panels):
    """Bind each reconstructed request to the original registration."""
    packets = json.loads(gzip.decompress((replay.HERE / "packets.json.gz").read_bytes()))
    queries = registry["stream"]["plan"]["queries"]
    require(set(packets) == set(panels), "packet inventory")
    for label, packet in packets.items():
        for arm in replay.ARMS["stream"]:
            req = replay.request(packet, arm)
            require(digest(req) == queries[f"{label}.{arm}.json"], label + " " + arm)
    return packets


def prepare(panel, label, folder, worker, repo, images):
    target = folder / "image"
    family = panel["family"]
    if family == "ordinary":
        if images is None:
            raise ValueError("Provide the graph images for an ordinary panel")
        target = images / panel["image"]
    elif family == "supplemental":
        root = repo / "bench/results/role-prefix-panels/guard-images"
        target.write_bytes(gzip.decompress((root / (label + ".gz")).read_bytes()))
    else:
        k = int(label.rsplit("-", 1)[1])
        edges = (alias_control(k) if family == "alias" else hub_control(k)).edges
        rows = folder / "rows.bin"
        rows.write_bytes(b"".join(struct.pack("<QQQ", s, 0, t) for s, t in edges))
        require(sha(rows) == panel["rows_digest"], label + " control")
        info = run(folder, [worker, "G-role", "build", rows, target], replay.FLAGS, 420)
        save(folder / "build.json", info)
        require(info["status"] == "ok" and not info["exit_code"], label + " build")
    require(sha(target) == panel["image"], label + " image")
    return target


def execute(args):
    registry, records = replay.load()
    panels = replay.verify(registry, records)
    replay.cross_check(ROOT, registry, panels)
    packets = inputs(registry, panels)
    names = {
        label for label, panel in panels.items() if args.scope == "full" or panel["family"] != "ordinary"
    }
    schedule = [
        (block, label, NAMES.get(arm, arm))
        for block, label, arm in replay.schedule(args.study, panels)
        if label in names and (not args.calibration or block == 0)
    ]
    worker, dest = args.worker.resolve(), args.output.resolve()
    meta = {
        "study": args.study,
        "scope": args.scope,
        "calibration": args.calibration,
        "worker": sha(worker),
        "platform": platform.platform(),
        "machine": platform.machine(),
        "schedule": schedule,
        "flags": replay.FLAGS,
        "timeout_s": 420,
    }
    dest.mkdir()
    save(dest / "plan.json", meta)
    images = {}
    for label in sorted(names):
        d = dest / label
        d.mkdir()
        images[label] = prepare(panels[label], label, d, worker, ROOT, args.images)
        for arm in replay.ARMS["stream"]:
            save(d / (arm + ".json"), replay.request(packets[label], arm))

    failures = 0
    with (dest / "outcomes.jsonl").open("xb") as log:
        for slot, (block, label, arm) in enumerate(schedule):
            here = dest / f"{slot:04d}"
            here.mkdir()
            panel = panels[label]
            q = dest / label / (arm + ".json")
            row = {"slot": slot, "block": block, "label": label, "arm": arm}
            try:
                require(
                    sha(q) == registry["stream"]["plan"]["queries"][f"{label}.{arm}.json"],
                    label + " request",
                )
                cmd = [worker, "G-" + panel["partition"], "reach", images[label], q]
                result = run(here, cmd, replay.FLAGS, 420)
                row["process"] = result
                require(
                    result["status"] == "ok"
                    and not result["exit_code"]
                    and not (here / "stderr").read_bytes(),
                    "process",
                )
                body = json.loads((here / "stdout").read_bytes())
                replay.check_worker(body, panel, arm, result["wall_ns"], label)
                row["status"] = "ok"
            except (ValueError, OSError, TypeError, KeyError) as e:
                failures += 1
                row.update(status="failed", reason=str(e))
            log.write(canonical(row))
            log.flush()
    require(sha(worker) == meta["worker"], "worker changed")
    for label, img in images.items():
        require(sha(img) == panels[label]["image"], label + " image changed")
    save(
        dest / "end.json",
        {
            "calls": len(schedule),
            "failed": failures,
            "files": {
                f.relative_to(dest).as_posix(): sha(f) for f in sorted(dest.rglob("*")) if f.is_file()
            },
        },
    )
    print(len(schedule), "assigned,", failures, "failures")
    return int(bool(failures))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("worker", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--study", choices=tuple(replay.ARMS), required=True)
    parser.add_argument("--scope", choices=("portable", "full"), default="portable")
    parser.add_argument("--images", type=Path)
    parser.add_argument("--calibration", action="store_true", help="check the first block only")
    opts = parser.parse_args()
    if opts.scope == "full" and not opts.images:
        parser.error("full requires --images")
    if opts.images:
        opts.images = opts.images.resolve()
    sys.exit(execute(opts))
