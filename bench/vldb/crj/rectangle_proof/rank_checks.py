"""Reproduce ordered rank and support controls without timing claims."""
import argparse
from collections import Counter, defaultdict
from dataclasses import asdict
from itertools import chain, product
import json

from ..oracle.cut import minimum
from .activation import evaluate as baseline
from .live_checks import _instances
from .price_checks import _additional
from .rank_shapes import hubs
from .ranked import evaluate
from .rectangle_checks import _staircase


MODES = {
    "prefix": dict(prefix=True),
    "runs": {},
    "universal": dict(prefix=True, guard="universal"),
    "dense": dict(prefix=True, guard="dense"),
    "full": dict(guard="dense"),
}


def _check(r, m, n, prefix):
    if r.failure or not r.cached_new <= r.promotions <= r.assignments <= n:
        raise ArithmeticError("invalid promotion count")
    if r.explicit != r.paid + r.cached_new + r.cached_conflict + r.cached_order:
        raise ArithmeticError("unpriced visit")
    if r.paid > r.events or not prefix and r.cached_order:
        raise ArithmeticError("unexpected paid or unindexed visit")
    if r.local_pairs > r.edges or r.updates > 3 * (n + r.local_pairs):
        raise ArithmeticError("unexpected histogram work")
    depth = 1 + max(0, n - 1).bit_length()
    if (r.histograms > depth * r.updates or r.width > r.promotions
            or r.segments > 2 * depth * r.lookups or r.interval_checks > r.width * r.segments):
        raise ArithmeticError("invalid index bound")
    if r.lookups > r.explicit + r.group_skips + r.direct_skips + m + r.dense_jumps:
        raise ArithmeticError("unpriced successor query")
    if (r.dense_slots > 2 * r.edges or r.dense_misses > r.locks * (n // 2)
            or r.dense_jumps > r.locks * (1 + n // 2)):
        raise ArithmeticError("unpriced support query")


def _compare(graph, left, right, plus, inverse):
    source = [(v, i + 1) for i, v in enumerate(left)]
    target = [(v, i + 2) for i, v in enumerate(right)]
    reached = graph.closure(left, plus, inverse)
    expected = sum(x * y for s, x in source for t, y in target if t in reached[s])
    args = dict(plus=plus, inverse=inverse)
    ordered, events = [], []
    old = baseline(graph, source, target, threshold=1, decisions=ordered, trace=events, **args)
    if old.count != expected:
        raise ArithmeticError("wrong baseline count")
    sizes = sorted((len(left), len(right)), reverse=True)
    trials = {}
    for mode, options in MODES.items():
        visits, log = [], []
        r = evaluate(graph, source, target, decisions=visits, trace=log, **args, **options)
        _check(r, *sizes, options.get("prefix", False))
        it = iter(ordered)
        if r.count != expected or events != log or not all(key in it for key in visits):
            raise ArithmeticError("answer or retained schedule changed")
        trials[mode] = r
    return old, trials


def finite():
    totals = defaultdict(lambda: defaultdict(Counter))
    losses = []
    for family, graph, a, b, plus, inverse, model in chain(_instances(), _additional()):
        if model != "meeting":
            continue
        all_rows = totals[family]
        index = all_rows["sparse"]["cases"]
        try:
            old, tests = _compare(graph, a, b, plus, inverse)
        except ArithmeticError as exc:
            raise ArithmeticError(f"{family} {index}") from exc
        all_rows["sparse"].update(cases=1, explicit=old.explicit, events=old.events)
        for name, run in tests.items():
            row = all_rows[name]
            row.update(cases=1, fewer=run.explicit < old.explicit)
            for key in ("explicit", "paid", "cached_new", "cached_order", "cached_conflict",
                        "promotions", "assignments", "lookups", "histograms", "segments",
                        "updates", "dense_slots", "dense_jumps", "universal_skips", "locks"):
                row[key] += getattr(run, key)
        for a, b in (("prefix", "runs"), ("prefix", "universal"), ("universal", "dense"),
                     ("dense", "full"), ("runs", "full")):
            if tests[a].explicit < tests[b].explicit:
                losses.append([family, index, a, b, tests[a].explicit, tests[b].explicit])
    return dict(totals=totals, visit_regressions=losses)


def _cost(graph, left, right):
    certs = {(s, t): _staircase(graph, set(), s, t, True, False, "meeting")
             for (s, _), (t, _) in product(left, right)}
    return minimum(certs).cost


def profile(n, name, k, holes, orders, modes):
    (graph, left, right), exact = hubs(n, k, name=name, holes=holes)
    if n <= 127:
        cost = _cost(graph, left, right)
        if exact is not None and exact != cost:
            raise ArithmeticError(f"closed form failed on {(n, name, k, holes)}")
        exact = cost
    if exact is None:
        raise ValueError("no independent price")
    trials = {}
    for inverse in orders:
        source, target = (right, left) if inverse else (left, right)
        runs = trials["column" if inverse else "row"] = {}
        events = None
        if n <= 127:
            events = []
            old = baseline(graph, source, target, threshold=1, inverse=inverse, trace=events)
            if old.count != n * n:
                raise ArithmeticError("wrong reference projection")
            runs["sparse"] = asdict(old)
        for mode in modes:
            options = MODES[mode]
            log = [] if events is not None else None
            r = evaluate(graph, source, target, inverse=inverse, trace=log, **options)
            _check(r, n, n, options.get("prefix", False))
            if not exact <= r.events <= 2 * exact or r.count != n * n or events != log:
                raise ArithmeticError("incorrect witness, schedule or projection")
            runs[mode] = asdict(r)
    return dict(name=name, n=n, hubs=k, holes=holes, optimum=exact, cut=n <= 127, trials=trials)


def small():
    shapes = ([(name, k, 0) for name in ("split", "interleaved") for k in (2, 3, 7)]
              + [("dilute", k, q) for k in (2, 3, 7) for q in (1, 7)]
              + [(name, 4, 0) for name in ("trap", "alternating")])
    grid = [profile(n, *case, (False, True), MODES) for n in (17, 127) for case in shapes]
    return dict(finite=finite(), profiles=grid)


def large(n):
    if n < 63:
        raise ValueError("large instances require n≥63")
    shapes = (("split", 7, 0, False), ("interleaved", 7, 0, False),
              ("trap", 4, 0, False), ("alternating", 4, 0, False),
              ("dilute", 7, 1, True), ("dilute", 7, 7, True))
    return [profile(n, name, k, q, [inv], ["full"]) for name, k, q, inv in shapes]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--large", type=int)
    args = parser.parse_args()
    print(json.dumps(large(args.large) if args.large else small(), sort_keys=True))
