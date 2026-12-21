"""Run matched component folds only after the primary and both earlier supplements close."""

import argparse
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from . import guarded_scope
from audit_pack import STORE, sha
from factor_compressed_receipts import ABORTS, read
from factor_compressed_trials import collect, order
from factor_diagnostic import encoded, write
from factor_panel import LIMITS, SCRATCH, environment, release
import factor_rematch as prior
from factor_scope import digest, require
from factor_verified import GUARD, MIN_SPACE, pressure
from run import TRIPLES
from worker import PIPE_STATUSES

REVISION = "48d472fb6bd6cac313d6be5dbe66e419b9dc0dbe"
MODES = ("direct", "guarded")
EARLIER = "c5cb2aff9e05a50150f032a4ffc09311ce6016db5e02533c02352cb6a4b04f5c"


def tasks(items):
    return ((job, mode) for _, mode, job in order(items, MODES))


def register(items):
    checks = [(digest(p.query), mode) for p, mode in tasks(items)]
    require(len(checks) == len(set(checks)) == 212)
    return dict(worker=REVISION, primary=prior.PRIMARY, earlier=EARLIER, triples=TRIPLES, store=STORE,
                scope=digest(encoded(guarded_scope.scope(items))), controls=list(MODES), fresh_process=True,
                limits=dict(LIMITS, scratch=SCRATCH, minimum_free=MIN_SPACE, stop_margin=GUARD),
                attempts=len(checks), schedule=digest(encoded(checks)))


def settings(mode, _folder):
    require(mode in MODES)
    flags = dict(environment("off"), TRIPLELIGHT_TRACE_PLAN="1", TL_OPTIONAL_MASS="direct")
    if mode == "guarded":
        flags["TL_FACTOR_PRODUCT"] = "guarded"
    return flags, LIMITS


def previous(primary, rematch):
    completed = prior.primary_closed(primary)
    require(read(rematch / "sequence.json") == dict(primary=completed, plan=EARLIER))
    require(digest((rematch / "timeout/schedule.json").read_bytes()) == EARLIER)
    plans = read(rematch / "timeout/schedule.json")
    require(plans["primary"] == prior.PRIMARY and plans["attempts"] == 48)
    require(digest((rematch / "blank/schedule.json").read_bytes()) == plans["blank"])
    bags = read(rematch / "blank/schedule.json")
    require(bags["assignments"] == 3)
    stops, outcomes = [], {}
    if completed["blocked"]:
        stops.append(completed["blocked"])
    for name, members in (("blank", range(3)), ("timeout", [f"{j:03}" for j in range(48)])):
        root = rematch / name
        stamp = read(root / "complete.json")
        require(stamp["worker"]["revision"] == prior.REVISION and sha(stamp["worker"]["sha256"]))
        done = 0
        queries = []
        for i, member in enumerate(members):
            result = read(root / f"{member}.json")
            status = result["reply"]["status"]
            require(sha(result["query"]))
            if name == "timeout":
                group, offset = divmod(i, len(plans["controls"]))
                expected = plans["controls"][(group + offset) % len(plans["controls"])]
                require(result["mode"] == expected)
                if offset:
                    require(result["query"] == queries[-1])
                else:
                    queries.append(result["query"])
            else:
                queries.append(result["query"])
            if status in ("space", "window"):
                stops.append(status)
                require(not (root / str(member)).exists())
                continue
            require(status in PIPE_STATUSES | ABORTS and (root / str(member) / "trace").is_file())
            require(stamp["source"] == dict(triples=TRIPLES, manifest=STORE))
            done += 1
        require(len(set(queries)) == len(queries) == 3)
        if name == "blank":
            require(digest(encoded(queries)) == bags["queries"])
        outcomes[name] = done
    first = stops[0] if stops else None
    return dict(primary=completed, earlier=prior.archive(rematch), attempted=outcomes,
                blocked=first, skips=Counter(stops))


def capture(items, plan, private, graph, worker, stop, history):
    reason = history["blocked"] or pressure(private.parent, stop)
    if reason:
        private.mkdir(mode=0o700)
        tool = release(worker, "wdbench-ids", REVISION)
        write(private / "schedule.json", plan)
        for i, (job, mode) in enumerate(tasks(items)):
            write(private / f"{i:03}.json", dict(query=digest(job.query), mode=mode, reply=dict(status=reason)))
        write(private / "complete.json", dict(source=None, worker=tool))
    else:
        collect(private, items, plan, graph, worker, stop, settings)
    write(private / "previous.json", history)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("register", "capture"))
    parser.add_argument("checkout", type=Path)
    parser.add_argument("schedule", type=Path)
    for name in ("private", "worker", "store", "primary", "rematch"):
        parser.add_argument("--" + name, type=Path)
    parser.add_argument("--stop")
    args = parser.parse_args()
    cases = list(guarded_scope.requests(args.checkout))
    frozen = register(cases)
    if args.mode == "register":
        write(args.schedule, frozen)
    else:
        require(args.schedule.read_bytes() == encoded(frozen))
        cutoff = datetime.strptime(args.stop, "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc).timestamp()
        checked = previous(args.primary, args.rematch)
        capture(cases, frozen, args.private, args.store, args.worker, cutoff, checked)
