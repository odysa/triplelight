"""Reproducible graph checks, including examples where fresh random bits hurt."""
from collections import Counter
from itertools import combinations, permutations, product
import json

from ..oracle.cut import minimum
from .sorted_lists import Graph


def _orders(vertices):
    for left, right in product(combinations(vertices, 2), repeat=2):
        yield from permutations(product(left, right))
    for target in vertices:
        yield from permutations((s, target) for s in vertices)


def census():
    vertices = range(3)
    pairs = list(product(vertices, repeat=2))
    orders = list(_orders(vertices))
    results = {}
    for meet in (False, True):
        counts = Counter()
        max_lag = 0
        for bits in range(1 << len(pairs)):
            graph = Graph(vertices, [edge for i, edge in enumerate(pairs) if bits >> i & 1])
            for order in orders:
                try:
                    schedule, plain, multi = graph.compare(order + order[:1], meet)
                except Exception as exc:
                    raise ArithmeticError(f"bits={bits}, order={order}, meet={meet}") from exc
                max_lag = max(max_lag, multi.max_lag)
                counts.update(dict(schedules=1, deadlines=len(schedule.deadlines),
                                   eager=schedule.eager.cost, one_bit=plain.plan.cost,
                                   fenced=multi.plan.cost, exclusions=multi.exclusions,
                                   strict=plain.plan.cost > multi.plan.cost))
        counts["max_lag"] = max_lag
        results["meeting" if meet else "direct"] = counts
    return {"graphs": 1 << len(pairs), "orders": len(orders), **results}


def _costs(graph, requests, meet=True):
    schedule, plain, multi = graph.compare(requests, meet)
    best = minimum({(s, t): graph.tests[s, t, meet] for s, t in requests})
    return dict(opt=best.cost, arbitrary_lag=schedule.clipped().cost, terminal=schedule.terminal().plan.cost,
                eager=schedule.eager.cost, forward=plain.plan.cost,
                reverse=schedule.replay(first_reverse=True).cost,
                fenced=multi.plan.cost, max_lag=multi.max_lag)


def examples(n=16):
    if n < 3:
        raise ValueError("need at least three sources")
    # Empty sources, with a long reverse posting above every source ID.
    star = Graph(range(2 * n + 1), [(u, 2 * n) for u in range(n, 2 * n)])
    leaf = [(s, 2 * n) for s in range(n)]
    # Every target is the next direct discovery in a single sorted forward posting.
    outstar = Graph(range(n + 1), [(0, t) for t in range(1, n + 1)])
    direct = [(0, t) for t in range(1, n + 1)]
    # Disjoint distractions, common witness at rank n, direct edge at rank n+1.
    s, t, hub = 2 * n, 2 * n + 1, 2 * n - 1
    edges = ([(s, u) for u in range(n - 1)] + [(u, t) for u in range(n - 1, 2 * n - 2)]
             + [(s, hub), (hub, t), (s, t)])
    delay = Graph(range(t + 1), edges)
    # Both opening choices have the same root degrees on the two graphs.
    twins = [Graph(range(4), [(1, 2), (1, other), (3 - other, 2)]) for other in (0, 3)]
    return {"n": n, "empty_sources": _costs(star, leaf), "out_star": _costs(outstar, direct),
            "early_meeting": _costs(delay, [(s, t)]), "twins": [_costs(g, [(1, 2)]) for g in twins]}


def fresh_example(meet):
    graph = Graph(range(1, 7), [(1, 5), (3, 4), (3, 5)])
    requests = [(1, 5), (2, 6), (1, 6), (3, 5)]
    costs = _costs(graph, requests, meet)
    outcomes = [graph.fresh(requests, meet, bits) for bits in product((False, True), repeat=4)]
    if sum(outcomes) <= 24 * costs["terminal"]:
        raise ArithmeticError("fresh coin counterexample disappeared")
    return dict(costs, fresh=outcomes, fresh_sum_16=sum(outcomes))


def fresh_family(n):
    """All demand roots have empty postings for an otherwise present predicate."""
    graph = Graph(range(3 * n + 2), [(3 * n, 3 * n + 1)])
    first = [(i, n + i) for i in range(n)]
    cross = [(i, n + j) for i, j in product(range(n), repeat=2) if i != j]
    last = [(2 * n + i, n + i) for i in range(n)]
    keys = first + cross + last
    schedule = graph.schedule(keys, True)
    if any(d.rounds for d in schedule.deadlines[n:]):
        raise ArithmeticError("unexpected fresh round after the diagonal")
    # Only the first n choices can affect the cost. Enumerate every bit string there.
    suffix = (False,) * (len(keys) - n)
    counts = Counter(graph.fresh(keys, True, bits + suffix) for bits in product((False, True), repeat=n))
    if counts != {n: 1, 2 * n: (1 << n) - 1}:
        raise ArithmeticError("unexpected distribution for fresh openings")
    return dict(n=n, costs=_costs(graph, keys), fresh_sum=sum(w * c for w, c in counts.items()),
                strings=sum(counts.values()))


def lag_twins(h):
    """One known demand. Both sorted lists have degree h+1 on every instance."""
    s, t = 2 * h, 2 * h + 1
    key = [(s, t)]

    def instance(i, j):
        # Direct edge at ranks i and j. All other neighbors are private to one posting.
        left = list(range(i - 1)) + list(range(t + 1, t + h + 2 - i))
        right = list(range(h, h + j - 1)) + list(range(t + h + 1, t + 2 * h + 2 - j))
        return Graph(range(4 * h + 2), key + [(s, v) for v in left] + [(v, t) for v in right])

    def observed(graph, x, y):
        a, b = graph.f[s], graph.r[t]
        return a.degree, b.degree, a.events[:x], b.events[:y]

    a, b = instance(h, h + 1), instance(h + 1, h)
    if observed(a, h - 1, h - 1) != observed(b, h - 1, h - 1):
        raise ArithmeticError("distinguishable prefixes")
    for i in range(1, h):
        for x, y in ((i, h), (h, i)):
            early = instance(x, y)
            if (observed(early, x - 1, y - 1) != observed(a, x - 1, y - 1)
                    or early.schedule(key, True).eager.cost != 2 * i):
                raise ArithmeticError("bad early-stop witness")
    costs = [_costs(g, key) for g in (a, b)]
    for g, c in zip((a, b), costs):
        if (g.schedule(key, True).clipped(h).cost != h or c["terminal"] != 2 * h - 1
                or c["forward"] + c["reverse"] != 4 * h - 1):
            raise ArithmeticError("lag comparison failed")
    return dict(h=h, degree=h + 1, lag_opt=h, early_witnesses=2 * (h - 1),
                forward=[c["forward"] for c in costs], reverse=[c["reverse"] for c in costs])


if __name__ == "__main__":
    report = dict(census=census(), examples=examples(), fresh_meeting=fresh_example(True),
                  fresh_direct=fresh_example(False), family=[fresh_family(n) for n in (2, 4, 8, 10)],
                  lag_twins=[lag_twins(h) for h in (1, 2, 4, 8, 16)])
    print(json.dumps(report, sort_keys=True, indent=2))
