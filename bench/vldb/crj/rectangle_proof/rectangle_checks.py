"""Cross-check weighted ordered rectangles against independent closure and cut."""
from collections import Counter
from dataclasses import asdict
from itertools import product
import json
from math import prod

from ..oracle.cut import Certificate, FREE, brute_force, minimum
from .reserve import MAX, evaluate
from .walks import Snapshot


def _staircase(graph, domain, s, t, plus, inverse, model):
    if graph.free(s, t, plus) is not None:
        return FREE
    left, right = graph.paths(s, t, inverse)
    a = left.arrival.get(t, len(left.events))
    b = right.arrival.get(s, len(right.events))
    points = []
    if model == "first":
        v = next((v for v in left.arrival if v not in domain), None)
        w = next((w for w in right.arrival if w not in domain), None)
        if v is not None and v == w:
            points.append((left.arrival[v], right.arrival[v]))
    if model == "meeting":
        points.extend((x, right.arrival[v]) for v, x in left.arrival.items() if v in right.arrival)
    return Certificate.witnesses(a, b, points)


def oracle(graph, sources, targets, *, plus=True, inverse=False, model="first"):
    """Independent scalar, exact static cut, and direct lattice check if small."""
    left, right = dict(sources), dict(targets)
    closure = graph.closure(left, plus, inverse)
    scalar = sum(a * b for s, a in left.items() for t, b in right.items() if t in closure[s])
    domain = left.keys() | right.keys()
    demands = {(s, t): _staircase(graph, domain, s, t, plus, inverse, model)
               for s in left for t in right}
    optimum = minimum(demands).cost
    bounds = Counter()
    for (s, t), cert in demands.items():
        bounds[0, s] = max(bounds[0, s], cert.points[-1][0])
        bounds[1, t] = max(bounds[1, t], cert.points[0][1])
    product_size = prod(x + 1 for x in bounds.values())
    checked = product_size <= 400_000
    if checked and brute_force(demands, limit=400_000).cost != optimum:
        raise ArithmeticError("independent vector enumeration disagrees with cut")
    return scalar, optimum, checked


def validate(graph, sources, targets, **options):
    scalar, optimum, brute = oracle(graph, sources, targets, **options)
    if scalar > MAX:
        raise ValueError("expected count exceeds contract")
    results = {}
    for order, mode in product(("rows", "columns"), ("plain", "matched", "reserve")):
        result = evaluate(graph, sources, targets, transpose=order == "columns", policy=mode, **options)
        if result.count != scalar or result.failure:
            raise ArithmeticError("wrong multiplicity or partial result")
        if result.bulk + result.explicit != len(sources) * len(targets):
            raise ArithmeticError("incomplete coverage")
        if not optimum <= result.events <= 2 * optimum:
            raise ArithmeticError("wrong comparator or competitive violation")
        results[order, mode] = result
    return optimum, brute, results


def hub(m, n):
    h = 0
    left = [(i + 1, 1 + i % 3) for i in range(m)]
    right = [(m + j + 1, 1 + j % 5) for j in range(n)]
    edges = [(i, h) for i, _ in left] + [(h, j) for j, _ in right]
    return Snapshot(range(m + n + 1), edges), left, right


def exhaustive():
    """All 512 directed 3-vertex graphs, two asymmetric factor arrangements."""
    arcs = list(product(range(3), repeat=2))
    plans = [([(0, 2), (1, 3)], [(0, 5)]),
             ([(0, 2), (1, 4), (2, 3)], [(0, 1), (1, 2)])]
    tallies = Counter()
    examples = {}
    regressions = []
    for mask in range(1 << len(arcs)):
        graph = Snapshot(range(3), (p for i, p in enumerate(arcs) if mask & (1 << i)))
        for index, plus, model in product(range(len(plans)), (False, True), ("direct", "first", "meeting")):
            sources, targets = plans[index]
            opt, brute, results = validate(graph, sources, targets, model=model, plus=plus)
            tallies["cuts"] += 1
            tallies["brute"] += brute
            tallies["runs"] += len(results)
            for order in ("rows", "columns"):
                plain, matched, reserved = (results[order, mode] for mode in ("plain", "matched", "reserve"))
                for name, comparison, control in (("matched", matched, plain), ("reserve", reserved, matched)):
                    x, y = comparison.events, control.events
                    key = name + ("_win" if x < y else "_loss" if x > y else "_tie")
                    tallies[key] += 1
                    if x > y:
                        regressions.append([mask, index, plus, model, order, name, opt, y, x])
                    if x != y and (key not in examples or abs(x - y) > examples[key]["delta"]):
                        examples[key] = dict(delta=abs(x - y), mask=mask, plan=index, plus=plus,
                                             model=model, order=order, optimum=opt, events=x, control=y)
                tallies["reservations"] += reserved.reserved
                tallies["redemptions"] += reserved.redeemed
    return dict(totals=tallies, extrema=examples, regressions=regressions)


def examples():
    rows = []
    for m, n in ((3, 1), (1, 9), (31, 4), (4, 31), (16, 16)):
        opt, _, results = validate(*hub(m, n))
        if opt != m + n or results["rows" if m >= n else "columns", "reserve"].events != opt:
            raise ArithmeticError("common exterior bound missed")
        rows.append(dict(m=m, n=n, optimum=opt, trials={f"{a}_{b}": asdict(result)
                                                       for (a, b), result in results.items()}))
    return rows


def trap(m):
    """One negative incident to the positive hub column forces exhaustion."""
    h, t, x = 0, 1, m + 2
    sources = [(i, 1) for i in range(2, x + 1)]
    edges = [(i, h) for i in range(2, x)] + [(h, t)]
    edges.extend((i, i + 1) for i in range(x, x + m + 2))
    graph = Snapshot(range(x + m + 3), edges)
    args = graph, sources, [(t, 1)]
    scalar, opt, _ = oracle(*args)
    naive = evaluate(*args, policy="unreserved")
    safe = evaluate(*args, policy="reserve")
    if scalar != m or naive.count != scalar or safe.count != scalar or opt != 2 * m + 3:
        raise ArithmeticError("trap answers disagree")
    if naive.events != 2 * opt + m - 1 or safe.events != 2 * opt or safe.redeemed != m - 1:
        raise ArithmeticError("unexpected trap costs")
    return dict(m=m, optimum=opt, unreserved=naive.events, reserved=safe.events)


if __name__ == "__main__":
    table = dict(finite=exhaustive(), hubs=examples(), traps=[trap(m) for m in (2, 5, 17, 101)])
    print(json.dumps(table, sort_keys=True, separators=(",", ":")))
