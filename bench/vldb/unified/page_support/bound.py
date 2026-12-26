"""Auditable lower bounds on the page cost of two-key enumerations.

All credits and budgets are integers in units of 1 / SCALE. Queries have
integer multiplicities. No heuristic choice is trusted by the verifier.
"""

from collections import Counter
from math import isqrt

SCALE = 1 << 20
AXES = ((0, 1), (1, 2), (0, 2))


def natural(n):
    if type(n) is not int or n < 0:
        raise ValueError("expected a nonnegative integer")
    return n


def cube_root(n):
    """Round the nonnegative real cube root down using only integer operations."""
    if n < 2:
        return n
    x = 1 << ((n.bit_length() + 2) // 3)
    while True:
        y = (2 * x + n // (x * x)) // 3
        if y >= x:
            return x
        x = y


def keys(edge):
    return tuple((i, edge[a], edge[b]) for i, (a, b) in enumerate(AXES))


class Problem:
    """One page can cover at most capacity distinct members of the relation."""

    def __init__(self, relation, capacity, demands=None):
        if not natural(capacity):
            raise ValueError("zero capacity")
        unique = set()
        for row in relation:
            edge = tuple(natural(x) for x in row)
            if len(edge) != 3:
                raise ValueError("expected three IDs")
            unique.add(edge)
        self.edges = tuple(sorted(unique))
        self.capacity = capacity
        self.legs = tuple(map(keys, self.edges))
        degree = Counter(q for row in self.legs for q in row)
        self.minimum = {q: (n + capacity - 1) // capacity for q, n in degree.items()}
        if demands is None:
            demands = dict.fromkeys(degree, 1)
        if not demands.keys() <= degree.keys():
            raise ValueError("only present prefixes belong in this model")
        self.weight = {q: natural(demands.get(q, 0)) for q in degree}

    def check(self, split):
        """A demand pays for triples of keys, pairs of keys and its own cardinality."""
        if split.keys() != self.weight.keys():
            raise ValueError("price domain differs from workload")
        capacity_cost = 0
        for q, w in self.weight.items():
            triangle, pair = split[q]
            residual = SCALE * w - natural(triangle) - natural(pair)
            if residual < 0:
                raise ValueError("price exceeds demand")
            capacity_cost += residual * self.minimum[q]
        return capacity_cost

    def certificate(self, split):
        """Cost if every edge is intact, and a safe decrement per extra copy."""
        value = self.check(split)
        discounts = []
        for qa, qb, qc in self.legs:
            a, b, c = split[qa], split[qb], split[qc]
            triangle = cube_root(27 * a[0] * b[0] * c[0] // self.capacity)
            pairs = (
                isqrt(4 * a[1] * b[1] // self.capacity),
                isqrt(4 * b[1] * c[1] // self.capacity),
                isqrt(4 * c[1] * a[1] // self.capacity),
            )
            intact = triangle + max(pairs)
            partial = min(pairs)
            value += intact
            # Upper-bound the possible loss with one and two additional copies.
            # Pool an increasing pair of discounts to avoid paying the second
            # discount alone. Work in half ticks to round only once.
            first = max(2 * (intact - partial), intact)
            discounts.extend((first, 2 * intact - first))
        return 2 * value, sorted(discounts, reverse=True)

    def lower(self, split, extra_copies=0):
        """Integer lower bound on weighted page touches, even with optimal routing."""
        value, discounts = self.certificate(split)
        value -= sum(discounts[:natural(extra_copies)])
        return (value + 2 * SCALE - 1) // (2 * SCALE)


def pure(problem, kind):
    prices = {}
    for q, w in problem.weight.items():
        v = w * SCALE
        prices[q] = {
            "capacity": (0, 0),
            "triangle": (v, 0),
            "pairs": (0, v),
        }[kind]
    return prices


def refine(problem, passes=4):
    """Propose triangle prices using rounded coordinate updates. See CHANNELS.md."""
    prices = pure(problem, "triangle")
    for _ in range(natural(passes)):
        for i in range(3):
            gain = Counter()
            for row in problem.legs:
                y = prices[row[(i + 1) % 3]][0]
                z = prices[row[(i + 2) % 3]][0]
                gain[row[i]] += cube_root(y * z * SCALE // problem.capacity)
            for q, total in gain.items():
                quota = problem.minimum[q]
                x = isqrt(total**3 // (SCALE * quota**3))
                prices[q] = (min(problem.weight[q] * SCALE, x), 0)
    return prices


def pair_prices(problem, triangle=None, passes=4):
    """Refine prices for one selected pair per edge with the unspent budget."""
    if triangle is None:
        triangle = pure(problem, "capacity")
    problem.check(triangle)
    cap = {q: problem.weight[q] * SCALE - triangle[q][0] for q in triangle}
    prices = cap.copy()
    for _ in range(natural(passes)):
        gain = Counter()
        for a, b, c in problem.legs:
            def score(pair):
                return prices[pair[0]] * prices[pair[1]]

            x, y = max(((a, b), (b, c), (c, a)), key=score)
            gain[x] += isqrt(prices[y] * SCALE // problem.capacity)
            gain[y] += isqrt(prices[x] * SCALE // problem.capacity)
        prices = {
            q: min(cap[q], gain[q] ** 2 // (SCALE * problem.minimum[q] ** 2))
            for q in triangle
        }
    return {q: (triangle[q][0], prices[q]) for q in triangle}


def proposals(problem):
    """All returned prices are proposals. A verifier needs only Problem.lower."""
    for kind in ("capacity", "triangle", "pairs"):
        yield kind, pure(problem, kind)
    triangle = refine(problem)
    yield "triangle_residual", triangle
    yield "pair_residual", pair_prices(problem)
    yield "both_residual", pair_prices(problem, triangle)

    # Balance the first and second discounts for uniform demand. Exploration
    # on arbitrary workloads is allowed because the certificate is pointwise.
    three = cube_root(27 * SCALE**3 // problem.capacity)
    two = isqrt(4 * SCALE**2 // problem.capacity)
    if three and two:
        mixed = {}
        for q, w in problem.weight.items():
            x = w * SCALE * two // (three + two)
            mixed[q] = (x, w * SCALE - x)
        yield "balanced_discounts", mixed
