"""Sharp information bounds from sampled scalar optima, independent of graph access."""

from fractions import Fraction
from itertools import combinations
from math import ceil, floor

from ..prefixes.report import check, natural
from .lottery import price, ratio, solve


def supports(costs, u, r):
    """Two endpoints for every possible supporting allocation at each sample.

    At price p a minimizer has E = C(p) - p U. Every other exact sample
    requires E + q U >= C(q). Also U <= E <= r U. Restrict to integer
    allocations before optimizing over lotteries.
    """
    result = {}
    for p, c in costs.items():
        low, high = max(u, ceil(Fraction(c, p + r))), c // (p + 1)
        for q, d in costs.items():
            if p < q:
                low = max(low, ceil(Fraction(d - c, q - p)))
            elif p > q:
                high = min(high, (c - d) // (p - q))
        check(low <= high, "no integer minimizer for quoted price")
        result[str(p)] = ((c - p * low, low), (c - p * high, high))
    least = max(c - p * u for p, c in costs.items())
    check(least <= r * u, "no feasible cell optimum")
    result["cells"] = ((least, u), (r * u, u))
    return result


def optimistic(costs, u):
    """Relevant corners of the largest abstract set consistent with the quotes.

    For a fixed integer U take the cheapest allowed E. No U above the
    event optimum e is needed since its owner uses at most e cells.
    Between intersections this lower boundary is affine. Both ends of
    every integer piece suffice for scalar prices. For deterministic
    minimax also keep the two integers surrounding the diagonal crossing.
    """
    e = costs[0]
    knots = [Fraction(u), Fraction(e), max(Fraction(c * u, e + p * u) for p, c in costs.items())]
    knots.extend(Fraction(c - d, p - q) for (p, c), (q, d) in combinations(costs.items(), 2))
    return sorted({(max(c - p * k for p, c in costs.items()), k)
                   for x in knots for k in (floor(x), ceil(x)) if u <= k <= e})


def adverse(groups, floors):
    """Max over common normalized prices, min over quotes, max over support endpoints.

    Each quote must supply a true minimizer. At a fixed adverse price the
    largest possible scalar optimum is therefore the cheapest among the
    worst points of each group. The points can coexist since each respects
    every quote. The envelope is affine between pairwise line crossings.
    """
    e, u = floors
    lines = {}
    for pair in groups.values():
        for x, y in pair:
            base = Fraction(x, e)
            lines[x, y] = base, Fraction(y, u) - base
    weights = {Fraction(0), Fraction(1)}
    for (a, b), (c, d) in combinations(lines.values(), 2):
        if b != d:
            w = (c - a) / (b - d)
            if 0 < w < 1:
                weights.add(w)

    def evaluate(w):
        values = {point: a + b * w for point, (a, b) in lines.items()}
        return min(max(values[k] for k in pair) for pair in groups.values())

    weight = max(sorted(weights), key=evaluate)
    return evaluate(weight), weight


def bounds(costs, cells, roots):
    """costs[p] is min(E+pU), cells is min U, roots bounds sharing per cell."""
    check(0 in costs and all(natural(p) and natural(c) for p, c in costs.items())
          and natural(cells) and natural(roots), "invalid price receipts")
    e, u = costs[0], cells
    if not e or not u:
        check(not u and not any(costs.values()), "inconsistent zero optimum")
        return dict(floors=(0, 0), deterministic=None, randomized=None, supports={})
    check(roots and u <= e, "impossible sharing bound")
    groups = supports(costs, u, roots)
    points = optimistic(costs, u)
    floors = e, u
    low = solve(lambda a, b: min(points, key=lambda x: price(x, a, b)))
    check(low["floors"] == floors, "wrong relaxed endpoints")
    pure_low = min(ratio(point, floors) for point in points)
    pure_high, choice = min((max(ratio(point, floors) for point in pair), label)
                            for label, pair in groups.items())
    high, weight = adverse(groups, floors)
    check(low["ratio"] <= pure_low <= pure_high and low["ratio"] <= high <= pure_high,
          "inconsistent robust bounds")
    return dict(floors=floors, supports=groups,
                deterministic=dict(lower=pure_low, upper=pure_high, use_price=choice),
                randomized=dict(lower=low["ratio"], upper=high, adverse_cell_weight=weight,
                                relaxed_dual=low["dual"]))
