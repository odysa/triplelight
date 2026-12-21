"""Independent finite verifier for first-label expiry and geometric packing."""
import argparse
from collections import Counter
from itertools import chain, product
import json

from .contact_traces import _prepare
from .live_checks import _instances
from .price_checks import _additional
from .probe_traces import _Replay
from .rank_checks import _cost
from .rank_dispatch import replay
from .rank_shapes import laggard, late_root, turnover
from .ranked import evaluate
from .residual import Missing
from .shrinking import Shrinking
from .slot_checks import Grid, shape


FAMILIES = {"last": laggard, "actual": late_root, "turnover": turnover}
TIMINGS = ("once", "boundary", "immediate", "pressure")


def _check(active, labels, target, direct, seen, start):
    uncovered = any(labels[i] not in seen and (not direct or i not in seen and labels[i] != target)
                    for i in range(start, len(labels)))
    if active.live != int(uncovered) or active.active(0) != uncovered:
        raise ArithmeticError("wrong suffix coverage")


def states():
    stats = Counter()
    for labels, t, direct in product(product(range(4), repeat=3), (0, 3), (False, True)):
        for schedule in product(range(-1, 4), repeat=4):
            active = Missing(1, labels, rows=range(3) if direct else None, columns=[t])
            seen = set()
            for pos in range(-1, 3):
                if pos >= 0:
                    active.step(labels[pos])
                _check(active, labels, t, direct, seen, max(0, pos))
                stats["cuts"] += 1
                for value, when in enumerate(schedule):
                    if when == pos:
                        seen.add(value)
                        active.hit(0, value)
                        _check(active, labels, t, direct, seen, max(0, pos))
                        stats["cuts"] += 1
            active.validate()
            stats.update(cases=1, deadlines=active.deadlines, probes=active.probes)
    return stats


def _small(graph, a, b, inverse, width):
    left = [(s, i + 2) for i, s in enumerate(a)]
    right = [(t, i + 1) for i, t in enumerate(b)]
    closure = graph.closure(a, True, inverse)
    scalar = sum(x * y for s, x in left for t, y in right if t in closure[s])
    transpose = len(a) < len(b)
    rows, columns = (b, a) if transpose else (a, b)
    events, visits = [], []
    reference = evaluate(graph, left, right, guard="dense", trace=events,
                         decisions=visits, inverse=inverse)
    if reference.count != scalar:
        raise ArithmeticError("incorrect weighted reference")
    for timing in TIMINGS:
        job = _Replay(graph, inverse, transpose)
        _prepare(job, rows, columns, lambda s, t: (t, s) if transpose else (s, t), True)
        trial = Shrinking(timing)
        _, decisions, result = replay(job, rows, columns, closure, "deficit",
                                      slot_width=width, renewal=trial)
        current = [(p[job.row], p[job.anchor], value) for _, *p, _, value in decisions]
        trace = [(int("fr".index(role) != job.row), root, v, end)
                 for _, _, _, role, root, _, v, end in job.events]
        if trace != events or current != visits:
            raise ArithmeticError("expired representative changed the retained execution")
        if result["rank_jumps"] != trial.evidence()["jumps"]:
            raise ArithmeticError("unreported jump")
        yield timing, trial.evidence(), result["contact_ordinal_checks"]


def mixed():
    stats = {name: Counter() for name in TIMINGS}
    losses = []
    cases = 0
    for family, graph, a, b, plus, inverse, model in chain(_instances(), _additional()):
        if model != "meeting" or not plus or not a or not b or not graph.known:
            continue
        if family == "grid" and len(a) == len(b):
            continue
        for when, obs, checks in _small(graph, a, b, inverse, 1):
            if when == "once":
                initial = checks
            elif checks > initial:
                losses.append([family, cases, when, initial, checks])
            stats[when].update(cases=1, checks=checks, jumps=obs["jumps"],
                               initial=int(bool(obs["phases"])),
                               repeated=int(len(obs["phases"]) > 1))
        cases += 1
    return dict(totals=stats, losses=losses)


def _profile(name, n, inverse):
    inputs = FAMILIES[name](n) if name in FAMILIES else shape(name, n)
    grid = Grid(inputs, inverse)
    for direct, timing in product((False, True), TIMINGS):
        trial = Shrinking(timing, direct=direct)
        raw = grid.measure("deficit", renewal=trial)
        stats = trial.evidence()
        if raw["rank_jumps"] != stats["jumps"]:
            raise ArithmeticError("inconsistent jump accounting")
        yield dict(family=name, n=n, inverse=inverse, direct=direct, timing=timing,
                   events=raw["events"], calls=raw["pairs"], nodes=raw["mask_nodes"],
                   checks=raw["contact_ordinal_checks"], price=grid.optimum, **stats)


def grid():
    results = []
    for name in (*FAMILIES, "skew", "split", "striped", "front", "surplus", "mixed"):
        for inverse in (False, True):
            results.extend(_profile(name, 128, inverse))
        if name in FAMILIES:
            results.extend(_profile(name, 256, False))
    return results


def prices():
    results = []
    for name, factory in FAMILIES.items():
        for k in range(3, 6):
            for mult in (4, 6):
                n = mult * k
                grid, claim = factory(n, k)
                exact = _cost(*grid)
                if claim != exact:
                    raise ArithmeticError(f"closed price mismatch on {name}, {n}, {k}")
                results.append([name, n, k, exact])
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    checks = dict(states=states, mixed=mixed, grid=grid, prices=prices)
    parser.add_argument("section", choices=tuple(checks))
    print(json.dumps(checks[parser.parse_args().section](), sort_keys=True))
