"""Exact offline minimax over a finite family supplied by a scalar cut oracle.

Costs are (events, cells). An oracle accepts (cell price, event price).
The adverse price is fixed independently of the realized lottery draw.
"""
from fractions import Fraction

from ..prefixes.report import check, natural


def price(point, a, b):
    return a * point[1] + b * point[0]


def ratio(point, floors):
    return max(Fraction(x, y) for x, y in zip(point, floors, strict=True))


def solve(oracle):
    """Expose a supporting face at the diagonal with exact integer queries.

    The event-minimizer starts below the diagonal E/e = U/u, the
    cell-minimizer above. At their common price, ask for an actual
    minimizer. A cheaper point replaces the endpoint on its side. The
    two-point chord then intersects the diagonal strictly lower, so no
    endpoint pair can recur. There are finitely many prefix cost pairs.
    """
    left, right = oracle(0, 1), oracle(1, 0)
    e, u = left[0], right[1]
    check(natural(e) and natural(u) and u <= e, "invalid endpoint minima")
    if not u:
        check(left == right == (0, 0), "zero cells and events must coincide")
        return dict(floors=(0, 0), ratio=None, lottery=(), dual=None)

    def gap(point):
        return point[0] * u - point[1] * e

    def answer(a, b, support, cost):
        x, y = (sum(w * point[i] for w, point in support) for i in (0, 1))
        value = Fraction(cost, a * u + b * e)
        check(sum(w for w, _ in support) == 1 and all(w > 0 for w, _ in support)
              and ratio((x, y), (e, u)) == value, "primal and dual disagree")
        return dict(floors=(e, u), ratio=value, lottery=support, dual=(a, b, cost))

    if gap(left) == 0:
        return answer(0, 1, ((Fraction(1), left),), e)
    if gap(right) == 0:
        return answer(1, 0, ((Fraction(1), right),), u)
    while True:
        check(gap(left) < 0 < gap(right) and left[0] < right[0] and left[1] > right[1],
              "oracle did not bracket the diagonal")
        slope = Fraction(right[0] - left[0], left[1] - right[1])
        a, b = slope.numerator, slope.denominator
        point = oracle(a, b)
        cost = price(point, a, b)
        check(cost <= price(left, a, b), "oracle exceeded feasible cut")
        if cost == price(left, a, b):
            weight = Fraction(gap(right), gap(right) - gap(left))
            return answer(a, b, ((weight, left), (1 - weight, right)), cost)
        if gap(point) == 0:
            return answer(a, b, ((Fraction(1), point),), cost)
        if gap(point) < 0:
            left = point
        else:
            right = point


def allocate(streams, certificates):
    """Return actual prefix lengths for the supported plans on complete profiles."""
    from ..postings.cut import minimum
    from ..postings.model import Prices

    lengths = {}

    def oracle(a, b):
        plan = minimum(streams, certificates, Prices(alpha=a, beta=b))
        cells = set()
        for root, k in plan.lengths.items():
            cells.update(streams[root][:k])
        point = sum(plan.lengths.values()), len(cells)
        check(price(point, a, b) == plan.cost, "incorrect cut cost")
        lengths[point] = plan.lengths
        return point

    result = solve(oracle)
    return result, [lengths[point] for _, point in result["lottery"]]
