"""Freeze a separate follow-up on the 73 OPTIONAL assignments, including four longer controls."""

import argparse
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
import re

from ..wildcard import capture, experiment, model
from audit_pack import STORE
from factor_compressed_receipts import read
from factor_compressed_trials import collect, order
from factor_diagnostic import encoded, write
from factor_panel import SCRATCH, release
from factor_scope import MANIFEST, digest, mirror, require
from factor_verified import GUARD, MIN_SPACE, pressure
from run import TRIPLES

STAGES = {"multiple": ("off", "chains"), "long": ("off", "chains"), "single": ("chain", "chains")}
SIZE = {"multiple": 2, "long": 4, "single": 67}
LIMITS = experiment.LIMITS


@dataclass(frozen=True)
class Job:
    key: str
    query: bytes
    branches: int
    mandatory: int
    private: int
    longer: bool

    @property
    def group(self):
        if self.longer:
            return "long"
        return "multiple" if self.branches > 1 else "single"


def jobs(checkout):
    require(digest(capture.PLAN.read_bytes()) == capture.REGISTERED)
    groups = {stage: [] for stage in STAGES}
    for item, shape in model.cases(checkout):
        if shape is None:
            continue
        job = Job(item.key, mirror(item.query), len(shape.chains), len(shape.mandatory), len(shape.private),
                  any(len(steps) > 1 for _, steps in shape.chains))
        groups[job.group].append(job)
    require({k: len(v) for k, v in groups.items()} == SIZE)
    require([j.query for j in groups["single"]] == [j.query for j in experiment.jobs(checkout)])
    return groups


def settings(mode, folder):
    if mode != "chains":
        require(mode in ("off", "chain"))
        return experiment.settings(mode, folder)
    flags, limits = experiment.settings("off", folder)
    return dict(flags, TL_FACTOR_PRODUCT="chains"), limits


def registration(groups):
    descriptors = [(s, job.key, digest(job.query), job.mandatory, job.private, job.branches, job.longer)
                   for s in STAGES for job in groups[s]]
    require(len(descriptors) == len({row[1] for row in descriptors}) == len({row[2] for row in descriptors}) == 73)
    stages = {}
    for stage, modes in STAGES.items():
        group = groups[stage]
        require(len(group) == SIZE[stage] and all(q.group == stage for q in group))
        seq = [(rotation, mode, digest(job.query)) for rotation, mode, job in order(group, modes)]
        require(len(seq) == len({(m, q) for _, m, q in seq}) == SIZE[stage] * len(modes))
        stages[stage] = dict(controls=list(modes), attempts=len(seq), schedule=digest(encoded(seq)))
    return dict(revision=1, domain=2658, optional=498, family=73, attempts=sum(s["attempts"] for s in stages.values()),
                inputs=digest(encoded(descriptors)), projection=capture.REGISTERED, stages=stages, order=list(STAGES),
                manifest=MANIFEST, store=STORE, triples=TRIPLES, fresh_process=True, threads=1,
                limits=dict(LIMITS, scratch=SCRATCH, minimum_free=MIN_SPACE, stop_margin=GUARD))


def lock(groups, revision):
    require(re.fullmatch("[0-9a-f]{40}", revision))
    return dict(registration(groups), worker=revision)


def stage(plan, key):
    return {k: v for k, v in plan.items() if k not in ("stages", "attempts")} | plan["stages"][key]


def acquire(groups, plan, worker, store, folder, stop):
    require(plan == lock(groups, plan["worker"]))
    tool = release(worker, "wdbench-ids", plan["worker"])
    folder.mkdir(mode=0o700)
    write(folder / "schedule.json", plan)
    phases = {}
    blocked = None
    for key in STAGES:
        current = stage(plan, key)
        blocked = blocked or pressure(folder, stop)
        if blocked:
            phases[key] = dict(blocked=blocked, assigned=current["attempts"])
            continue
        dest = folder / key
        collect(dest, groups[key], current, store, worker, stop, settings)
        statuses = Counter(read(dest / f"{i:03}.json")["reply"]["status"] for i in range(current["attempts"]))
        phases[key] = dict(blocked=None, assigned=current["attempts"], statuses=statuses)
        if {"window", "space"} & statuses.keys():
            blocked = "incomplete"
    require(release(worker, "wdbench-ids", plan["worker"]) == tool)
    write(folder / "complete.json", dict(worker=tool, phases=phases))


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
    selected = jobs(args.checkout)
    if args.operation == "register":
        write(args.registration, registration(selected))
    else:
        require(args.registration.read_bytes() == encoded(registration(selected)))
        frozen = lock(selected, args.revision)
        if args.operation == "lock":
            write(args.schedule, frozen)
        else:
            require(args.schedule.read_bytes() == encoded(frozen))
            end = datetime.strptime(args.stop, "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc)
            acquire(selected, frozen, args.worker, args.store, args.private, end.timestamp())
