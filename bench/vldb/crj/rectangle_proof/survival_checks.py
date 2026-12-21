"""Audit exact overlap prices by propagating a distribution over physical choices."""
from collections import Counter, defaultdict
from fractions import Fraction
from itertools import chain, product
import json

from ..oracle.cut import minimum
from .live_checks import _instances
from .price_checks import _additional
from .ranked import evaluate as fixed
from .rectangle_checks import _staircase
from .renewal import evaluate, opportunities
from .survival import price
from .walks import Snapshot


def distribution(sets):
    """Independent forward law. Keep an owner if it belongs to the current set."""
    weights = {}
    out = []
    for group in sets:
        kept = {v: weights[v] for v in group if v in weights}
        lost = Fraction(1) - sum(kept.values())
        out.append(lost)
        weights = {v: kept.get(v, 0) + lost / len(group) for v in group}
    return tuple(out)


def abstract():
    # Each nonzero bit mask is one of seven possible nonempty witness sets.
    alphabet = [frozenset(i for i in range(3) if mask & (1 << i)) for mask in range(8)]
    best = {(): Fraction()}
    totals = Counter()
    strict = None
    gaps = []
    for n in range(1, 6):
        for masks in product(range(1, 8), repeat=n):
            sets = [alphabet[v] for v in masks]
            proof = price(sets)
            if proof.misses != distribution(sets):
                raise ArithmeticError("renewal differs from explicit owner law")
            previous = [best[masks[:i] + masks[i + 1:]] for i in range(n)]
            worst = best[masks] = max(proof.expected, *previous)
            if not proof.expected <= worst <= proof.upper:
                raise ArithmeticError("guarded subsequence exceeds dual")
            totals["cases"] += 1
            totals["guard_can_hurt"] += proof.expected < worst
            totals["strict_upper"] += worst < proof.upper
            if worst < proof.upper:
                gap = proof.upper - worst
                if strict is None or gap > strict:
                    gaps.append(dict(masks=masks, unguarded=str(proof.expected),
                                     worst=str(worst), upper=str(proof.upper)))
                    strict = gap
    return dict(totals=totals, strict_records=gaps)


def _prices(offers):
    result = Counter()
    for stream in offers.values():
        sets = [row.witnesses for row in stream]
        for label, weights in (("visits", None), ("moves", [row.transfer for row in stream])):
            proof = price(sets, weights)
            result[label] += proof.expected
            result[label + "_upper"] += proof.upper
            if label == "visits" and proof.misses != distribution(sets):
                raise ArithmeticError("explicit probability disagrees")
    return result


def _validate(offers, choices, enabled):
    selected = {(s, t): v for s, t, v in choices}
    transfers = consumed = 0
    for t, stream in offers.items():
        owner = None
        for step in stream:
            choice = selected.get((step.row, t))
            if choice is not None:
                if choice not in step.witnesses or owner in step.witnesses:
                    raise ArithmeticError("wrong refresh opportunity")
                transfers += step.transfer
                consumed += 1
                owner = choice
            elif not enabled and owner not in step.witnesses:
                raise ArithmeticError("missing refresh")
    if consumed != len(choices):
        raise ArithmeticError("unexplained or duplicate refresh")
    return transfers


def _experiment(graph, left, right, plus, inverse, seeds):
    a = [(s, i + 1) for i, s in enumerate(left)]
    b = [(t, i + 2) for i, t in enumerate(right)]
    closure = graph.closure(left, plus, inverse)
    count = sum(x * y for s, x in a for t, y in b if t in closure[s])
    cfg = dict(plus=plus, inverse=inverse)
    original, order = [], []
    start, offers = opportunities(graph, a, b, trace=original, decisions=order, **cfg)
    base = fixed(graph, a, b, **cfg)
    dense = fixed(graph, a, b, guard="dense", **cfg)
    if count != start.count or count != base.count or count != dense.count:
        raise ArithmeticError("wrong reference projection")
    estimates = _prices(offers)
    trials = []
    invariant = None
    for seed, guard in product(seeds, (None, "dense")):
        events, visits, choices = [], [], []
        result = evaluate(graph, a, b, seed=seed, choices=choices, trace=events,
                          decisions=visits, guard=guard, **cfg)
        remaining = iter(order)
        if result.count != count or original != events or not all(v in remaining for v in visits):
            raise ArithmeticError("different result or purchases")
        moves = _validate(offers, choices, guard is not None)
        if invariant is None:
            invariant = result.updates - moves
        if (result.updates != invariant + moves or result.assignments != len(choices)
                or result.paid != start.paid or result.explicit != result.paid + len(choices)):
            raise ArithmeticError("replacement charge mismatch")
        trials.append(dict(seed=seed, dense=bool(guard), visits=result.explicit, moves=moves,
                           changes=result.cached_conflict, width=result.width))
    # Fractions are strings to avoid silently rounding the exact denominators.
    return dict(events=start.events, sparse=start.explicit, fixed=base.explicit,
                fixed_dense=dense.explicit, paid=start.paid, fixed_updates=invariant,
                expected=str(start.paid + estimates["visits"]),
                guarded_upper=str(start.paid + estimates["visits_upper"]),
                expected_moves=str(estimates["moves"]), move_upper=str(estimates["moves_upper"]),
                trials=trials)


def finite():
    totals = defaultdict(Counter)
    losses = []
    for family, graph, left, right, plus, inverse, model in chain(_instances(), _additional()):
        if model != "meeting":
            continue
        row = totals[family]
        i = row["cases"]
        trial = _experiment(graph, left, right, plus, inverse, [i + 1347])
        row["cases"] += 1
        for key in ("events", "sparse", "fixed", "fixed_dense", "paid"):
            row[key] += trial[key]
        for check in trial["trials"]:
            variant = "dense" if check["dense"] else "plain"
            ref = trial["fixed_dense" if check["dense"] else "fixed"]
            row[variant] += check["visits"]
            row[variant + "_losses"] += check["visits"] > ref
            row[variant + "_wins"] += check["visits"] < ref
            if check["visits"] > ref:
                losses.append([family, i, variant, ref, check["visits"]])
    return dict(totals=totals, losses=losses)


def fixture(n, left_blocks, right_blocks, shift):
    if n % 3 or n < 3:
        raise ValueError("expected three equally sized classes")
    left = [4 + 2 * n + i for i in range(n)]
    right = [4 + 3 * n + i for i in range(n)]
    edges = []
    for i in range(n):
        a = 3 * i // n if left_blocks else i % 3
        b = ((3 * i // n if right_blocks else i % 3) + shift) % 3
        x, y = 4 + i, 4 + n + i
        edges.extend(((left[i], x), (x, a), (x, 3), (3, y), (b, y), (y, right[i])))
    return Snapshot(range(4 + 4 * n), edges), left, right


def matrix(n=48):
    results = []
    for args in product((False, True), (False, True), range(3)):
        graph, left, right = fixture(n, *args)
        certs = {(s, t): _staircase(graph, set(), s, t, True, False, "meeting")
                 for s, t in product(left, right)}
        optimum = minimum(certs).cost
        if optimum != 8 * n:
            raise ArithmeticError("mismatched-hub price failed")
        trial = _experiment(graph, left, right, True, False, range(32))
        if not optimum <= trial["events"] <= 2 * optimum:
            raise ArithmeticError("wrong retained schedule cost")
        results.append(dict(layout=args, n=n, optimum=optimum, **trial))
    return results


if __name__ == "__main__":
    print(json.dumps(dict(abstract=abstract(), finite=finite(), matrix=matrix()), sort_keys=True))
