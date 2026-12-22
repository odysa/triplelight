"""Matched COUNT mirrors over all one-chain originals, frozen before numeric tail observations."""

import argparse
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
import re

from . import capture, model
from audit_pack import STORE
from budget_report import validate
from factor_compressed_receipts import read
from factor_compressed_trials import collect, order
from factor_diagnostic import encoded, write
from factor_panel import SCRATCH, environment, release
from factor_scope import MANIFEST, digest, mirror, parse, require
from factor_verified import GUARD, MIN_SPACE, pressure
from run import TRIPLES

PRIMARY = ("chain", "chain-reverse", "chain-race")
STAGES = {"primary": PRIMARY, "ordinary": ("off",), "packed": ("packed",)}
POLICIES = dict(zip(PRIMARY, ("Root", "Reverse", "Race"), strict=True), packed="Race")
EXTRA = dict(TL_OPTIONAL_ROOTS="packed", TL_PACKED_TAIL="stream", TL_PACKED_SOURCE="all",
             TL_PACKED_FILTER="fence", TL_PACKED_MULTI="window", TL_PACKED_TRACE="1",
             TL_PACKED_SCRATCH="roles", TL_PACKED_BORROW="split")
LIMITS = dict(timeout=3, grace=2, startup_timeout=60, memory_mb=1024,
              cache_mb=64, max_rows=100000, max_bytes=32 << 20)


@dataclass(frozen=True)
class Job:
    key: str
    query: bytes
    binary: int
    required: int
    private: int
    inverse: bool
    same: bool


def jobs(checkout):
    require(digest(capture.PLAN.read_bytes()) == capture.REGISTERED)
    family = list(model.cases(checkout))
    require(len(family) == 498 and sum(s is not None for _, s in family) == 73)
    for original, source in family:
        if source is None or len(source.chains) != 1 or len(source.chains[0][1]) != 1:
            continue
        mandatory, arms = parse(original.query)
        ((link, (predicate,)),) = source.chains
        child = link[2]
        first, second = [t for (t,), _ in arms if child in t]
        require(first == link and second[1] == predicate)
        require(len(mandatory) + len(arms) <= 18)
        binary = sum(model.variable(o) for _, _, o in mandatory)
        yield Job(original.key, mirror(original.query), binary, len(mandatory), len(source.private),
                  second[2] == child, first[1] == predicate)


def settings(mode, _folder):
    require(mode in POLICIES or mode == "off")
    flags = dict(environment("off"), TRIPLELIGHT_TRACE_PLAN="1")
    if mode != "off":
        flags["TL_OPTIONAL_MASS"] = "chain-race" if mode == "packed" else mode
    if mode == "packed":
        flags.update(EXTRA)
    return flags, LIMITS


def memory(folder, shutdown):
    """A complete fresh worker writes exactly one 1 GiB budget ledger."""
    file = folder / "budget-1"
    lines = file.read_bytes().splitlines() if file.exists() else []
    if not lines:
        require(shutdown != "complete")
        return None
    require(len(lines) == 1)
    record = read(file)
    validate(record, 1, LIMITS["memory_mb"])
    return record


def register(items):
    require(len(items) == len({j.key for j in items}) == len({j.query for j in items}) == 67)
    cells = [(j.key, digest(j.query), j.binary, j.required, j.private, j.inverse, j.same) for j in items]
    axes = Counter((b, r, p, i, s) for _, _, b, r, p, i, s in cells)
    phases = {}
    for label, modes in STAGES.items():
        sequence = [(r, mode, digest(job.query)) for r, mode, job in order(items, modes)]
        require(len(sequence) == len(items) * len(modes))
        phases[label] = dict(controls=list(modes), attempts=len(sequence), schedule=digest(encoded(sequence)))
    return dict(version=1, manifest=MANIFEST, store=STORE, triples=TRIPLES, assignments=digest(encoded(cells)),
                domain=2658, family=498, admitted=73, eligible=len(items), projection=capture.REGISTERED,
                phases=phases, stage_order=list(STAGES), shape=sorted([*t, n] for t, n in axes.items()),
                unary=sum(not j.binary for j in items), inverse=sum(j.inverse for j in items),
                shared_predicate=sum(j.same for j in items), packed=EXTRA, threads=1, fresh_process=True,
                limits=dict(LIMITS, scratch=SCRATCH, minimum_free=MIN_SPACE, stop_margin=GUARD))


def lock(items, revision):
    require(re.fullmatch("[0-9a-f]{40}", revision))
    return dict(register(items), worker=revision)


def stage(plan, label):
    return {k: v for k, v in plan.items() if k != "phases"} | plan["phases"][label]


def acquire(items, plan, worker, store, folder, stop):
    require(plan == lock(items, plan["worker"]) and pressure(folder.parent, stop) is None)
    initial = release(worker, "wdbench-ids", plan["worker"])
    folder.mkdir(mode=0o700)
    write(folder / "schedule.json", plan)
    phases = {}
    stopped = None
    for label in STAGES:
        stopped = stopped or pressure(folder, stop)
        current = stage(plan, label)
        if stopped:
            phases[label] = dict(blocked=stopped, assigned=current["attempts"])
            continue
        group = folder / label
        collect(group, items, current, store, worker, stop, settings)
        statuses = Counter(read(group / f"{i:03}.json")["reply"]["status"] for i in range(current["attempts"]))
        phases[label] = dict(blocked=None, assigned=current["attempts"], statuses=statuses)
        if {"window", "space"} & statuses.keys():
            stopped = "incomplete"
    require(release(worker, "wdbench-ids", plan["worker"]) == initial)
    write(folder / "complete.json", dict(worker=initial, phases=phases))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("register", "lock", "acquire"))
    parser.add_argument("checkout", type=Path)
    parser.add_argument("registration", type=Path)
    for name in ("schedule", "worker", "store", "private"):
        parser.add_argument("--" + name, type=Path)
    parser.add_argument("--revision")
    parser.add_argument("--stop")
    args = parser.parse_args()
    cohort = list(jobs(args.checkout))
    if args.operation == "register":
        write(args.registration, register(cohort))
    else:
        require(args.registration.read_bytes() == encoded(register(cohort)))
        frozen = lock(cohort, args.revision)
        if args.operation == "lock":
            write(args.schedule, frozen)
        else:
            require(args.schedule.read_bytes() == encoded(frozen))
            cutoff = datetime.strptime(args.stop, "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc)
            acquire(cohort, frozen, args.worker, args.store, args.private, cutoff.timestamp())
