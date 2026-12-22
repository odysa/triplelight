"""Run the two frozen settings in fresh embedded workers. Preserve failures and unstarted assignments."""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
import re

from . import runner, scope
from audit_pack import require
from factor_compressed_trials import attempt
from factor_diagnostic import encoded, inputs, write
from factor_meter import Meter
from factor_panel import environment, release
from factor_verified import pressure
from prepare import digest

ASSIGNED = "c461da88f361d3b0520512871bc8720a9512ce6306918ed81c40be44cd4a8f71"
SCHEDULE = runner.OUTPUT / "schedule.json"


def settings(mode, folder):
    require(mode in scope.MODES, "unexpected anchor policy")
    flags = environment("off")
    flags["TRIPLELIGHT_TRACE_PLAN"] = "1"
    if mode == "product":
        flags["TL_FACTOR_ANCHORS"] = "product"
    return flags, scope.BUDGET


def register(checkout, revision):
    require(re.fullmatch("[0-9a-f]{40}", revision), "source must be a full revision")
    data = scope.describe(checkout)
    require(digest(encoded(data)) == ASSIGNED
            and (runner.OUTPUT / "scope.json").read_bytes() == encoded(data), "different anchor trial")
    return dict(scope=ASSIGNED, order=data["order"], worker=revision, attempts=data["attempts"])


def stamp(folder, record):
    ledger, trace = folder / "budget-1", folder / "trace"
    return [digest(encoded(record)), *[digest(file.read_bytes()) if file.exists() else None for file in (ledger, trace)]]


def execute(checkout, worker, store, private, schedule, stop):
    raw = encoded(schedule)
    require(SCHEDULE.read_bytes() == raw, "worker revision or registration changed")
    private.mkdir(mode=0o700)
    write(private / "schedule.json", schedule)
    tool = release(worker, "wdbench-ids", schedule["worker"])
    meter, states, history, stopped = Meter(), Counter(), [], None
    jobs, _ = scope.cohort(checkout)
    with inputs("mirrors", store) as (graph, source), ThreadPoolExecutor(max_workers=1) as pool:
        for i, (mode, query) in enumerate(scope.order(jobs)):
            folder = private / f"{i:03}"
            stopped = stopped or pressure(private, stop)
            if stopped:
                folder.mkdir(mode=0o700)
                record = dict(query=digest(query.query), mode=mode, reply=dict(status=stopped))
            else:
                record = attempt(worker / "wdbench-ids", graph, folder, mode, query, meter, pool,
                                 configure_worker=settings)
            write(folder / "raw.json", record)
            history.append(stamp(folder, record))
            states[record["reply"]["status"]] += 1
            if (i + 1) % 4 == 0:
                print(i + 1, states, flush=True)
    require(tool == release(worker, "wdbench-ids", schedule["worker"]), "changed executable")
    require(len(history) == schedule["attempts"], "incomplete order")
    write(private / "complete.json", dict(worker=tool, source=source, schedule=digest(raw),
                                          states=states, responses=digest(encoded(history))))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("lock", "capture"))
    parser.add_argument("checkout", type=Path)
    parser.add_argument("revision")
    for field in ("private", "worker", "store", "output"):
        parser.add_argument("--" + field, type=Path)
    parser.add_argument("--stop")
    args = parser.parse_args()
    plan = register(args.checkout, args.revision)
    if args.mode == "lock":
        write(args.output, plan)
    else:
        cutoff = datetime.strptime(args.stop, "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc).timestamp()
        execute(args.checkout, args.worker, args.store, args.private, plan, cutoff)
