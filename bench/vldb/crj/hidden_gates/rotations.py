"""Construct explicit actions from the pooled tail probabilities."""
from dataclasses import dataclass
from fractions import Fraction as F
from itertools import pairwise
from math import lcm


@dataclass(frozen=True)
class Schedule:
    reverse: int
    hints: tuple
    order: tuple


def _shape(solution):
    n = len(solution.prior) - 1
    total, q = solution.cumulative, solution.q
    b = n + 2 - len(q)
    support = [i for i, (u, v) in enumerate(pairwise(q)) if u > v]
    if b == n:
        return n, b, support, F(0)
    m, e = support[:2]
    whole = total[e] / (e + b)
    late = (total[e] - total[m]) / (e - m)
    split = (solution.rank / q[e] - whole) / (late - whole) if late > whole else F(0)
    if not 0 <= split <= 1:
        raise ArithmeticError("required rank charge outside the two rotations")
    return n, b, support, split


def _groups(b, support, x, split):
    m = support[0]
    ends = [0]
    if x == m or split:
        ends.append(b + m)
    ends.extend(b + i for i in support if m < i <= x)
    return [(i, j) for i, j in pairwise(ends) if j > i]


def _action(n, b, x, groups, shift):
    """Rotate zero and paid ranks in each group using the same quantile."""
    hints, order = [], [None] * x
    for i, j in groups:
        offset = int(shift * (j - i))
        for pos in range(i, j):
            slot = i + (pos - i + offset) % (j - i)
            label = n - 1 - pos
            if slot < b:
                hints.append(label)
            else:
                order[slot - b] = label
    return Schedule(n - b - x, tuple(hints), tuple(order))


def draw(solution, randbelow):
    """One exact schedule in linear arithmetic work. randbelow(k) is uniform on range(k)."""
    n, b, support, split = _shape(solution)
    if b == n:
        return Schedule(0, tuple(range(b)), ())

    def coin(p):
        return randbelow(p.denominator) < p.numerator

    q = solution.q
    for x in support:
        if coin(1 - q[x + 1] / q[x]):
            break
    groups = _groups(b, support, x, x > support[0] and coin(split))
    units = lcm(*(j - i for i, j in groups))
    return _action(n, b, x, groups, F(randbelow(units), units))


def lottery(f, solution):
    if f.n != len(solution.prior) - 1:
        raise ValueError("family size differs from the solved game")
    return schedules(solution)


def schedules(solution):
    """Expand every action for small exact checks. Prefer draw for one sample."""
    n, b, support, split = _shape(solution)
    if b == n:
        yield F(1), Schedule(0, tuple(range(b)), ())
        return
    q = solution.q
    for x in support:
        p = split if x > support[0] else F(0)
        for share, separate in ((1 - p, False), (p, True)):
            if not share:
                continue
            groups = _groups(b, support, x, separate)
            thresholds = {F(0), F(1)}
            for i, j in groups:
                thresholds.update(F(k, j - i) for k in range(1, j - i))
            for low, high in pairwise(sorted(thresholds)):
                weight = (q[x] - q[x + 1]) * share * (high - low)
                yield weight, _action(n, b, x, groups, low)
