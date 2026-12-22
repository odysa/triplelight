"""Launch one low-priority embedded worker per assignment and retain all private responses."""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import gzip
from pathlib import Path
import re
import shutil

from ..anchors import scope, trials
from . import design, reference
from .partition import require
from factor_compressed_trials import attempt
from factor_diagnostic import encoded, inputs, write
from factor_meter import Meter
from factor_panel import environment, release
from factor_verified import pressure
from prepare import digest

PIN = "9271a4ad15c32254f96a2835b721a290b5bd488fccb2b6cee6efc43874dfa22e"
SCHEDULE = reference.OUTPUT / "schedule.json"
START = 16 << 30
RESERVE = scope.MIN_SPACE + scope.SCRATCH + (128 << 20)


def register(checkout, revision):
    require(re.fullmatch("[0-9a-f]{40}", revision), "expected a full revision")
    raw = encoded(design.describe(checkout))
    require(digest(raw) == PIN and design.PLAN.read_bytes() == raw, "different scope or guards")
    return dict(plan=PIN, worker=revision, attempts=444, initial_free=START, step_free=RESERVE)


def settings(mode, directory):
    require(mode in design.MODES, "unknown arm")
    flags = environment("off")
    flags["TRIPLELIGHT_TRACE_PLAN"] = "1"
    if mode == "mixed":
        flags["TL_FACTOR_ANCHORS"] = "mixed"
    return flags, scope.BUDGET


def archive(folder, record):
    with (folder / "raw.json.gz").open("xb") as out:
        with gzip.GzipFile(fileobj=out, mode="wb", compresslevel=2, mtime=0) as stream:
            stream.write(encoded(record))
    return trials.stamp(folder, record)


def capture(opts, plan):
    require(SCHEDULE.read_bytes() == encoded(plan), "unregistered worker")
    stop = datetime.strptime(opts.stop, "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc).timestamp()
    private = opts.private
    private.mkdir(mode=0o700)
    write(private / "schedule.json", plan)
    worker = release(opts.worker, "wdbench-ids", plan["worker"])
    meter = Meter()
    tasks = list(design.assignments(opts.checkout))
    require(shutil.disk_usage(private).free >= START, "insufficient headroom")
    states, seals, halt = Counter(), [], None
    with inputs("mirrors", opts.store) as (graph, source), ThreadPoolExecutor(max_workers=1) as pool:
        for i, (mode, job) in enumerate(tasks):
            folder = private / f"{i:03}"
            halt = halt or pressure(private, stop)
            if not halt and shutil.disk_usage(private).free < RESERVE:
                halt = "space"
            if halt:
                folder.mkdir(mode=0o700)
                record = dict(query=digest(job.query), mode=mode, reply=dict(status=halt))
            else:
                record = attempt(
                    opts.worker / "wdbench-ids",
                    graph,
                    folder,
                    mode,
                    job,
                    meter,
                    pool,
                    configure_worker=settings,
                )
            seals.append(archive(folder, record))
            states[record["reply"]["status"]] += 1
            if (i + 1) % 4 == 0:
                print(i + 1, states, flush=True)
    require(worker == release(opts.worker, "wdbench-ids", plan["worker"]), "executable changed")
    require(len(seals) == plan["attempts"], "incomplete assignment")
    write(
        private / "complete.json",
        dict(
            worker=worker,
            schedule=digest(encoded(plan)),
            source=source,
            states=states,
            responses=digest(encoded(seals)),
        ),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("register", "capture"))
    parser.add_argument("checkout", type=Path)
    parser.add_argument("revision")
    for field in ("worker", "store", "private", "output"):
        parser.add_argument("--" + field, type=Path)
    parser.add_argument("--stop")
    args = parser.parse_args()
    plan = register(args.checkout, args.revision)
    if args.action == "register":
        write(args.output, plan)
    else:
        capture(args, plan)
