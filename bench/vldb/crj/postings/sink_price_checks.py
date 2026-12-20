"""Verify mixed sink bills against all chronological orders at multiple prices."""
from collections import Counter
from fractions import Fraction
from itertools import product
import json

from ..oracle.graph import Cursor, Graph, offline
from .cut import minimum
from .model import Prices
from .sink_checks import orders
from .sink_price import priced

PRICES = ((0, 1), (1, 0), (1, 1), (4, 1), (16, 1), (2, 3))


def shared_sink():
    g = Graph(range(1, 40), [(1, 2), (2, 1), (1, 3), (2, 3)]+[(v, 39) for v in range(5, 39)])
    return g, [(1, 39), (2, 39)]


def _stream(adj, role, root):
    cursor = Cursor(root, adj)
    previous = None
    while not cursor.done:
        yield role, cursor.pending[0], previous
        previous = cursor.step()


def _optima(graph, requests, plus, inverse, width):
    a, b = graph.orient(inverse)
    streams = {}
    for s, t in requests:
        for role, v, adj in (("f", s, a), ("r", t, b)):
            if (role, v) not in streams:
                streams[role, v] = list(_stream(adj, role, v))

    def frontier(certs):
        return tuple(minimum(streams, certs, Prices(alpha=a, beta=b)).cost for a, b in PRICES)

    costs = [f for _, f in orders(graph, requests, plus, inverse, width, objective=frontier)]
    return list(map(min, zip(*costs, strict=True)))


def joint_lower(curve, roots, alpha, beta):
    """Intersect all valid dual inequalities and the root multiplicity interval."""
    lines = [(r["alpha"], r["beta"], r["dual"]) for r in curve]
    lo = max((y+a+roots*b-1)//(a+roots*b) for a, b, y in lines)
    hi = max((y+a+b-1)//(a+b) for a, b, y in lines)

    def price(u):
        e = max(u, max(((y-a*u+b-1)//b for a, b, y in lines if b), default=u))
        return alpha*u + beta*e

    if any(b > 1 for _, b, _ in lines):
        # Non-unit delivery slopes can create rounding jumps. Keep this
        # fallback for the tiny checks and require an explicit small range.
        if hi-lo > 4096:
            raise ValueError("large curves require unit delivery bids")
        return min(map(price, range(lo, hi+1)))
    while lo < hi:
        mid = (lo+hi)//2
        if price(mid) > price(mid+1):
            lo = mid+1
        else:
            hi = mid
    return price(lo)


def check(graph, rows, plus, inverse, width):
    exact = _optima(graph, rows, plus, inverse, width)
    answers = offline(graph, rows, plus, inverse).decisions
    roots = max(len({v for v, _ in rows}), len({v for _, v in rows}), 1)
    curve = []
    for a, b in PRICES:
        c, actual = priced(graph, rows, plus, inverse, width, a, b)
        if actual != answers:
            raise ArithmeticError("financing changed answers")
        curve.append(c)
    for c, optimum in zip(curve, exact, strict=True):
        a, b = c["alpha"], c["beta"]
        joint = joint_lower(curve, roots, a, b)
        simple = a*curve[1]["dual"]+b*curve[0]["dual"]
        upper = min(a*r["items"] + b*r["events"] for r in curve)
        if not (max(c["dual"], simple) <= joint <= optimum <= upper <= c["paid"]
                <= c["max_roles"]*c["dual"]):
            raise ArithmeticError("incorrect dual, feasibility, or mixed-price bound")
        c.update(optimum=optimum, joint=joint, simple=simple)
    return curve


def exhaustive(n, requests, fixed, arcs):
    totals = Counter()
    worst = Fraction()
    for mask in range(1 << len(arcs)):
        graph = Graph(range(n), fixed + [e for i, e in enumerate(arcs) if mask >> i & 1])
        for inv, plus, width in product((False, True), (False, True), (1, 4)):
            totals["instances"] += 1
            curve = check(graph, requests, plus, inv, width)
            for c in curve:
                totals["policy_runs"] += 1
                totals["orders_priced"] += 2
                totals["lift_dual"] += c["joint"] > c["dual"]
                totals["lift_both"] += c["joint"] > max(c["dual"], c["simple"])
                totals["unread"] += c["unread_credit"] > 0
                totals["with_cycles"] += c["cycles"] > 0
                worst = max(worst, Fraction(c["paid"], c["optimum"] or 1))
    return dict(totals, largest_ratio=str(worst))


def audit():
    simple = exhaustive(3, [(0, 2), (1, 2)], [], list(product(range(3), repeat=2)))
    joint = exhaustive(4, [(0, 2), (1, 3)], [(0, 1), (1, 0), (2, 3), (3, 2)],
                       [(i, i) for i in range(4)] + list(product((0, 1), (2, 3))))
    graph, rows = shared_sink()
    return dict(exhaustive=simple, coupled_cycles=joint, duplicate_posting=check(graph, rows, True, False, 1))


if __name__ == "__main__":
    print(json.dumps(audit(), indent=2, sort_keys=True))
