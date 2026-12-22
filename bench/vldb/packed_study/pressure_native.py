"""Verify a complete native scope sequence against the independently checked phase geometry."""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
from itertools import accumulate
import json
from pathlib import Path
import re

from phase_replay import ARCHIVE, CASES, REGRESSION, ROOT, fixture, load, phases, same, verify
from pressure_collect import PROTOCOL
from pressure_counts import Trace
from pressure_replay import FILE as GEOMETRY, replay
from pressure_study import group_phases, require


FILE = ROOT / "sequences.json.gz"
PRIOR = "ae305420dea3f2444c1ee90e855f1c9f5a67df3e890c7a0d21b65987fc0a0e0f"
ARMS = ("forward", "shrink", "exact", "memory", "both", "extra")


def compact(temporary, table):
    return dict(allocations=int(temporary != 0), volume=temporary, maximum=temporary,
                table=table, peak=temporary+table)


def opening_events(trace, prior, entry, arm):
    space, row = prior["forward", 0]
    if arm in entry["choices"]:
        decision = entry["choices"][arm]
        ceiling = entry["original"][3] if arm == "both" else 4
        trace.opening(decision, row["groups"] + int(arm == "extra"), ceiling)
        if decision["fits"]:
            peak, d, calls, table, temporary, _ = decision["plan"]
            vectors = {0: 0, 2: 1, 3: 1, 4: 2}[d]
            space = compact(temporary, table)
            require(space["peak"] == peak, "attainment")
            row = dict(row, groups=calls, descriptors=d, scalar=calls-vectors, vector=vectors)
        else:
            space, row = prior["aligned", 0]
    return dict(space), dict(row, arm=arm)


def replay_events(trace, prior, entry, arm, step):
    space, row = prior["forward", step]
    if arm != "forward":
        fixed = arm == "shrink"
        reduced = trace.replay(fixed)
        require(reduced == entry["again"][step-1][0][1 if fixed else 2], "replay optimum")
        row = dict(row, scratch=reduced)
        space = compact(reduced, 16 if row["groups"] else 0)
    return dict(space), dict(row, arm=arm)


def expected():
    require(sha256(GEOMETRY.read_bytes()).hexdigest() == PRIOR, "changed pressure study")
    geometry = load(GEOMETRY)
    replay(geometry)
    axis = tuple(accumulate(fixture()["lengths"], initial=0))
    groups = group_phases(load(ARCHIVE)["rows"])
    for entry in geometry["rows"]:
        case, cap = entry["case"], entry["cap"]
        demand, held = (CASES | REGRESSION)[case]
        prior = groups[case, cap]
        for arm in ARMS:
            for step, span in enumerate(phases(demand, held)):
                trace = Trace(axis, span, held, cap)
                if not step:
                    space, work = opening_events(trace, prior, entry, arm)
                else:
                    space, work = replay_events(trace, prior, entry, arm, step)
                space.update(heap_peak=entry["heap"][arm][step] - (work["slot"] if step else 0),
                             heap_volume=space["volume"] + (0 if step else work["slot"]) + 2328*work["plain"],
                             live=0 if step else work["slot"])
                yield trace.stats, space, work


def metrics(actual, prediction):
    plan, space, work = actual
    label = tuple(work[k] for k in ("case", "cap", "arm", "phase"))
    require(same(plan, prediction[0]), f"planner observations {label}")
    require(same(space, prediction[1]), f"heap or allocation observations {label}")
    require(same(work, prediction[2]), f"answer or workload {label}")
    local = {k: space[k] for k in ("allocations", "volume", "peak", "table", "maximum")}
    result = verify((space, work), (local, prediction[2]))
    result.update(plan)
    return result


def sequence(totals, family, runs):
    reference = max(runs["forward"])
    for mode, peaks in runs.items():
        entry = totals[f"{family}_{mode}"]
        high = max(peaks)
        entry["max"] = max(high, entry["max"])
        entry["sum_max"] += high
        entry["better"] += high < reference
        entry["worse"] += high > reference
        entry["tied"] += high == reference
        entry["peak_on_replay"] += max(peaks[1:]) >= peaks[0]


def summarize(data):
    require(set(data) == {"worker", "revision", "protocol", "index", "rows"}
            and data["protocol"] == PROTOCOL and re.fullmatch("[0-9a-f]{40}", data["revision"])
            and re.fullmatch("[0-9a-f]{64}", data["worker"]), "unregistered worker")
    require(same(data["index"], dict(table=16, sha=fixture()["sha"])), "changed V5 bytes")
    totals = defaultdict(Counter)
    sequences = defaultdict(lambda: defaultdict(list))
    for actual, prediction in zip(data["rows"], expected(), strict=True):
        counters = metrics(actual, prediction)
        _, space, work = actual
        case, cap, mode = work["case"], work["cap"], work["arm"]
        family = "ordinary" if case in CASES else "adversarial"
        kind = "replay" if work["phase"] else "acquire"
        for label in ("all", f"{family}_{mode}", f"{family}_{mode}_{kind}"):
            totals[label].update(counters)
        # Only the opening sample includes the retained array allocation.
        lease = work["slot"] if work["phase"] else 0
        sequences[family, case, cap][mode].append(space["heap_peak"] + lease)
    for (family, _, _), runs in sequences.items():
        sequence(totals, family, runs)
    require(totals["all"]["cases"] == 1800, "incomplete matrix")
    return dict(totals)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", nargs="?", type=Path, default=FILE)
    print(json.dumps(summarize(load(parser.parse_args().archive)), sort_keys=True, indent=2))
