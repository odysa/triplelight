"""Validate sparse positive activation and quantify where one pivot remains insufficient."""
from collections import Counter, defaultdict
from dataclasses import asdict
from itertools import chain, product
import json

from ..oracle.cut import minimum
from .activation import evaluate
from .activation_shapes import shape
from .live_checks import _instances
from .price_checks import _additional
from .rectangle_checks import _staircase
from .retirement import evaluate as retired


MODES = {
    "forward": dict(symmetric=False),
    "membership": dict(threshold=1 << 30),
    "frequent": {},
    "sparse": dict(threshold=1),
    "pivot": dict(threshold=1, pivots=1),
    "two": dict(threshold=1, pivots=2),
}


def _validate(stats, size, options):
    indexed = options.get("symmetric", True)
    threshold = options.get("threshold", 2)
    if stats.explicit != stats.paid + stats.cached_deep + stats.cached_first:
        raise ArithmeticError("visit classes do not partition explicit calls")
    if stats.paid > stats.events or indexed and stats.cached_first:
        raise ArithmeticError("charged an unavailable event or missed a first-label proof")
    checks = stats.explicit + stats.direct_skips + stats.group_skips + stats.rare_skips
    if stats.scanned != checks or stats.local_pairs > stats.edges:
        raise ArithmeticError("unpriced membership check")
    bits = max(1, size.bit_length())
    if stats.rare_skips > (threshold - 1) * stats.edges:
        raise ArithmeticError("too many rare singleton checks")
    layers = 1 << stats.promotions
    if stats.rewrites > layers * size * bits:
        raise ArithmeticError("deleted interval did not double")
    if stats.local_hops > (stats.local_pairs * layers + stats.successors) * (bits + 1):
        raise ArithmeticError("path compression bound exceeded")


def compare(graph, left, right, plus, inverse):
    a = [(s, i + 1) for i, s in enumerate(left)]
    b = [(t, i + 2) for i, t in enumerate(right)]
    trace, order = [], []
    args = dict(plus=plus, inverse=inverse)
    original = retired(graph, a, b, trace=trace, decisions=order, **args)
    signs = graph.closure(left, plus, inverse)
    expected = sum(x * y for s, x in a for t, y in b if t in signs[s])
    if original.count != expected:
        raise ArithmeticError("wrong reference count")
    runs = {}
    prior = order
    for name, mode in MODES.items():
        log, visits = [], []
        result = evaluate(graph, a, b, trace=log, decisions=visits, **args, **mode)
        if result.failure or result.count != expected or trace != log:
            raise ArithmeticError("ordered purchases or weighted count changed")
        before = iter(prior)
        if not all(key in before for key in visits):
            raise ArithmeticError("residual order changed")
        if name in ("sparse", "frequent") and visits != prior:
            raise ArithmeticError("label storage policy changed decisions")
        _validate(result, min(len(a), len(b)), mode)
        prior = visits
        runs[name] = result
    return original, runs


def finite():
    results = defaultdict(lambda: defaultdict(Counter))
    regressions, tradeoffs = [], []
    for family, graph, a, b, plus, inverse, model in chain(_instances(), _additional()):
        if model != "meeting":
            continue
        rows = results[family]
        index = rows["retire"]["runs"]
        try:
            start, modes = compare(graph, a, b, plus, inverse)
        except ArithmeticError as error:
            raise ArithmeticError(f"{family} {index}") from error
        rows["retire"].update(runs=1, explicit=start.explicit, events=start.events)
        frequent = modes["frequent"]
        sparse = modes["sparse"]
        if sparse.scanned < frequent.scanned:
            tradeoffs.append([family, index, sparse.scanned, frequent.scanned])
        previous = None
        for name, trial in modes.items():
            row = rows[name]
            for key in ("scanned", "successors", "local_pairs", "local_hops", "rewrites",
                        "cached_first", "cached_deep", "paid", "promotions", "explicit", "preclosed"):
                row[key] += getattr(trial, key)
            row["saved"] += trial.explicit < start.explicit
            if previous is not None and previous.scanned < trial.scanned:
                regressions.append([family, index, name, previous.scanned, trial.scanned])
            previous = trial
    return dict(totals=results, scanned_regressions=regressions, threshold_tradeoffs=tradeoffs)


def profile(name, n, modes):
    args, exact = shape(name, n)
    if n <= 128:
        graph, a, b = args
        certs = {(s, t): _staircase(graph, set(), s, t, True, False, "meeting")
                 for (s, _), (t, _) in product(a, b)}
        cost = minimum(certs).cost
        if exact is not None and cost != exact:
            raise ArithmeticError("closed-form cost disagrees with direct final cut")
        exact = cost
    records = {}
    reference = None
    if n <= 128:
        reference = []
        records["retire"] = asdict(retired(*args, trace=reference))
    for mode in modes:
        trace = []
        trial = evaluate(*args, trace=trace, **MODES[mode])
        if (trial.count != n * n or not exact <= trial.events <= 2 * exact
                or reference is not None and reference != trace):
            raise ArithmeticError("wrong answer, work or event sequence")
        _validate(trial, n, MODES[mode])
        if name == "barrier":
            target = n * n if mode in ("forward", "membership") else 2 * n - 1
            if trial.events != 8 * n - 2 or trial.scanned != target:
                raise ArithmeticError("barrier witness failed")
        reference = trace
        records[mode] = asdict(trial)
    return dict(n=n, name=name, optimum=exact, trials=records)


if __name__ == "__main__":
    fixtures = ("shared", "delayed", "barrier", "private", "split")
    profiles = [profile(name, n, MODES) for n in (2, 8, 128) for name in fixtures]
    for name, modes in (("shared", ("sparse", "pivot")), ("delayed", ("forward", "pivot")),
                        ("barrier", ("sparse", "pivot")), ("private", ("pivot",)), ("split", ("two",))):
        profiles.append(profile(name, 32768, modes))
    print(json.dumps(dict(finite=finite(), profiles=profiles), sort_keys=True, separators=(",", ":")))
