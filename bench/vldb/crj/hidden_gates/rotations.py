"""Construct explicit actions from the pooled tail probabilities."""
from dataclasses import dataclass
from fractions import Fraction as F
from itertools import pairwise

from .pool import triangle


@dataclass(frozen=True)
class Schedule:
    reverse: int
    hints: tuple
    order: tuple


def _rotate(b, x, ends):
    """Uniform marginal shifts using one shared uniform variate across blocks."""
    groups = [(i, j) for i, j in pairwise([0, *ends]) if j > i]
    if not groups:
        yield F(1), ()
        return
    thresholds = {F(k, j - i) for i, j in groups for k in range(j - i + 1)}
    ranks = [0] * b + list(range(1, x + 1))
    for low, high in pairwise(sorted(thresholds)):
        result = []
        for i, j in groups:
            split = i + int(low * (j - i))
            result.extend(ranks[split:j] + ranks[i:split])
        yield high - low, tuple(result)


def lottery(f, solution):
    """Zero ranks query the corresponding z label. Positive ranks are BFS order."""
    q = solution.q
    t = len(q) - 2
    b = f.n - t
    if not t:
        yield F(1), Schedule(0, tuple(range(b)), ())
        return

    support = [i for i, (u, v) in enumerate(pairwise(q)) if u > v]
    m, e = support[:2]
    whole = F(triangle(e), e + b)
    late = F(triangle(e) - triangle(m), e - m)
    split = (solution.rank / q[e] - whole) / (late - whole) if late > whole else F(0)
    if not 0 <= split <= 1:
        raise ArithmeticError("required rank outside the two rotations")

    for x in support:
        if x == m:
            options = [(F(1), [b + m])]
        else:
            ends = [b + i for i in support if m < i <= x]
            options = [(1 - split, ends), (split, [b + m, *ends])]
        for share, boundaries in options:
            if share:
                for weight, ranks in _rotate(b, x, boundaries):
                    labels = sorted(range(len(ranks)), key=ranks.__getitem__)
                    hints = tuple(f.n - 1 - i for i in labels[:b])
                    order = tuple(f.n - 1 - i for i in labels[b:])
                    yield (q[x] - q[x + 1]) * share * weight, Schedule(t - x, hints, order)
