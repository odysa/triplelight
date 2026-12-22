"""Exact capacity comparison for every acquisition and replay in the prior native worker."""
import argparse
from collections import defaultdict
import gzip
from hashlib import sha256
from itertools import accumulate
import json
from pathlib import Path

from phase_replay import ARCHIVE, CASES, REGRESSION, fixture, load, phases, summarize
from pressure import Source, replay, require
from pressure_check import candidates, missing, verify


PROTOCOL = "4ea82d890de41a5533a54e0147389e03e56fdd90"
PIN = "870c5dac51a99ce30313e8d85e53c64a3e245e6e06d95c5487256408c772ed22"


def group_phases(rows):
    events = defaultdict(dict)
    for allocation, work in rows:
        events[work["case"], work["cap"]][work["arm"], work["phase"]] = allocation, work
    return events


def opening(source, calls, maximum):
    frontier = list(candidates(source.axis, source.window, source.cap, calls + 1))
    require(min(p[2] for p in frontier) == calls
            and min(p[1] for p in frontier if p[2] == calls) == maximum, "changed call prices")
    options = {}
    for label, amount, limit in (("memory", calls, 4), ("both", calls, maximum), ("extra", calls+1, 4)):
        source.jumps = 0
        plan = source.solve(amount, limit)
        jumps = source.jumps
        verify(source, plan, frontier, amount, limit)
        phases = list(source.groups(plan))
        options[label] = dict(plan=plan, jumps=jumps, fits=plan.peak <= source.cap,
                              boundaries=[last for first, last in phases])
    return options


def profile(axis, case, cap, records):
    demand, held = (CASES | REGRESSION)[case]
    source = Source(axis, (demand[0], *held, demand[1]), cap)
    first, head = records["forward", 0]
    aligned, aligned_work = records["aligned", 0]
    slot = head["slot"]
    options = opening(source, head["groups"], aligned_work["descriptors"])
    again = []
    measured = defaultdict(list)
    for step, request in enumerate(phases(demand, held)):
        for arm in ("copy", "vector", "forward", "aligned"):
            space, work = records[arm, step]
            require(space["heap_peak"] == space["maximum"] + (0 if step else slot)
                    + 2328 * work["plain"], "decoder charge changed")
            measured[arm].append(space["heap_peak"] + (slot if step else 0))
        if step:
            check = replay(axis, request, held, cap)
            require(missing(axis, request, held, cap) == (check.calls, check.exact)
                    and check.calls == work["groups"] and check.fixed == work["scratch"]
                    and check.exact <= check.shrink <= check.fixed, "replay price mismatch")
            again.append((check, 2328 * work["plain"]))
    models = dict(measured)
    for label, basis, rank in (("shrink", "forward", 1), ("exact", "forward", 2),
                               ("exact_aligned", "aligned", 2)):
        models[label] = [measured[basis][0]] + [slot + check[rank] + decode for check, decode in again]
    for label, option in options.items():
        if option["fits"]:
            models[label] = [slot + option["plan"].temporary + 2328 * head["plain"]] + models["exact"][1:]
        else:
            models[label] = models["exact_aligned"]
    return dict(case=case, cap=cap, scratch=source.cap, slot=slot,
                original=(first["peak"], aligned["peak"], head["descriptors"],
                          aligned_work["descriptors"], head["groups"]),
                choices=options, again=again, heap=models)


def collect():
    require(sha256(ARCHIVE.read_bytes()).hexdigest() == PIN, "different worker")
    prior = load(ARCHIVE)
    summarize(prior)
    axis = tuple(accumulate(fixture()["lengths"], initial=0))
    rows = [profile(axis, case, cap, group)
            for (case, cap), group in group_phases(prior["rows"]).items()]
    require(len(rows) == 50, "incomplete matched workload")
    return dict(protocol=PROTOCOL, worker=PIN, rows=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    path = parser.parse_args().archive
    raw = (json.dumps(collect(), sort_keys=True, separators=(",", ":")) + "\n").encode()
    require(len(raw) <= 32 << 20, "oversize evidence")
    with path.open("xb") as f, gzip.GzipFile(filename="", fileobj=f, mode="wb", mtime=0) as target:
        target.write(raw)
