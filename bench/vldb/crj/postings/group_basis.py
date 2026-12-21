"""Certify a fixed finite game using only a proposed list of deterministic orders."""
from fractions import Fraction as F
from math import lcm

from . import group_random as game


def solve(matrix):
    """Solve A x = 1 over the rationals using fraction-free elimination."""
    n = len(matrix)
    rows = [list(row)+[1] for row in matrix]
    divisor = 1
    for i in range(n-1):
        if not rows[i][i]:
            swap = next((k for k in range(i+1, n) if rows[k][i]), None)
            if swap is None:
                raise ValueError("singular support")
            rows[i], rows[swap] = rows[swap], rows[i]
        pivot = rows[i][i]
        tail = rows[i][i+1:]
        for j in range(i+1, n):
            scale = rows[j][i]
            rows[j][i+1:] = [(x*pivot-y*scale)//divisor for x, y in zip(rows[j][i+1:], tail, strict=True)]
        divisor = pivot
    answer = [None]*n
    for i in reversed(range(n)):
        row = rows[i]
        rhs = row[-1]-sum(y*z for y, z in zip(row[i+1:n], answer[i+1:], strict=True))
        if not row[i]:
            raise ValueError("singular support")
        answer[i] = F(rhs, row[i])
    denominator = lcm(*(x.denominator for x in answer))
    terms = [int(x*denominator) for x in answer]
    if any(sum(a*b for a, b in zip(row, terms, strict=True)) != denominator for row in matrix):
        raise AssertionError("elimination left a nonzero residual")
    return answer


def column(instance, labels, probes):
    """The matrix payoff is the cap minus the additive regret."""
    gain = [b+instance.s-len(probes) for _, b, _ in labels]
    for j, i in enumerate(probes, 1):
        _, b, a = labels[i]
        gain[i] = b+instance.cap-a-j
    return gain


def certificate(instance, orders):
    """Use neither the column-discovery tolerances nor its claims of optimality."""
    n = len(orders)
    labels = list(instance.labels())[:n]
    if not n or len(labels) != n:
        raise ValueError("support must fit inside the active prefix")
    for ids in orders:
        if (not isinstance(ids, list) or len(ids) > instance.s or len(set(ids)) != len(ids)
                or not all(type(i) is int and 0 <= i < n for i in ids)
                or not all(labels[a][0] <= labels[b][0] for a, b in zip(ids, ids[1:]))):
            raise ValueError("invalid single-pass order")
    matrix = [column(instance, labels, order) for order in orders]
    target = solve(matrix)
    mass = solve(list(zip(*matrix, strict=True)))
    if min(target) <= 0 or min(mass) < 0 or sum(target) != sum(mass):
        raise ValueError("nonpositive or incompatible primal and dual weights")
    norm = sum(mass)
    law = [(x/norm, order) for x, order in zip(mass, orders, strict=True) if x]
    # These direct checks cover every placement, even outside the proposed
    # prefix, and every admissible deterministic response to the dual.
    upper, worst, size = game.review(instance, law)
    lower = game.dual(instance, target)
    if lower > upper:
        raise AssertionError("inconsistent game bounds")
    return lower, upper, worst, size, law
