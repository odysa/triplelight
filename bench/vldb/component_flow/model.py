"""Forward-only negative certificates in a sorted-posting cost model.

Count each prefix seek, prefix count and primary-cursor advance once.
The exact expected cost uses no Monte Carlo or sampled permutations.
"""

from bisect import bisect_left
from dataclasses import dataclass
from fractions import Fraction
from math import inf


def seek(row, target):
    j = bisect_left(row, target)
    return row[j] if j < len(row) else inf


@dataclass(frozen=True)
class Instance:
    primary: tuple[tuple[int, ...], ...]
    fixed: tuple[tuple[int, ...], ...]

    def __post_init__(self):
        if not self.primary or not self.fixed:
            raise ValueError("missing list family")
        for row in self.primary + self.fixed:
            if tuple(sorted(set(row))) != row or not all(type(x) is int and x >= 0 for x in row):
                raise ValueError("expected sorted distinct unsigned keys")

    def heads(self, target):
        return tuple(seek(row, target) for row in self.primary)

    def targets(self, c):
        return tuple(seek(row, c) for row in self.fixed)

    def centers(self):
        return sorted(set().union(*self.primary))


def partition(sizes, k):
    if not sizes or min(sizes) < 1 or sum(sizes) != k:
        raise ValueError("invalid group sizes")
    i = 0
    parts = []
    for n in sizes:
        parts.append(range(i, i + n))
        i += n
    return parts


@dataclass(frozen=True)
class Trace:
    primary: tuple[int, ...]
    fixed: tuple[int, ...]
    hit: int | None
    visits: int

    @property
    def cost(self):
        return sum(self.primary) + sum(self.fixed)


def sweep(instance, sizes, *, scalar=False, reset=False):
    """Scalar and aligned have the same cyclic group discipline.
    Reset is the source-order control. The last group can be shorter.
    """
    groups = partition(sizes, len(instance.fixed))
    g = 0
    heads = list(instance.heads(0))
    primary = [1] * len(heads)
    fixed = [0] * len(instance.fixed)
    visits = 0
    hit = None
    while (c := min(heads)) < inf:
        visits += 1
        if reset:
            g = 0
        for _ in groups:
            end = c
            for i in groups[g]:
                fixed[i] += 1
                end = max(end, seek(instance.fixed[i], c))
            g = (g + 1) % len(groups)
            if end > c:
                break
        else:
            hit = c
            break
        if scalar:
            end = c + 1
        if end == inf:
            break
        for i, h in enumerate(heads):
            if h < end:
                heads[i] = seek(instance.primary[i], end)
                primary[i] += 1
    return Trace(tuple(primary), tuple(fixed), hit, visits)


def probability(n, k):
    """A rational safe skip probability for a fresh independent coin."""
    if k == 1 or n == 1:
        return Fraction(0)
    if k == 2:
        return Fraction(n, 2 * (n + 1))
    return Fraction(k, 2 * k + 3)


def ratio(n, k):
    if n == 1 or k == 1:
        return Fraction(k + 1, 2)
    if k == 2:
        return Fraction(2) - Fraction(1, 2 * (n + 1))
    return (k + 2 - probability(n, k)) / 2


def actions(targets, c, last, multi, p):
    """(probability, exposed end, witness, number of probes).
    Prioritize the smallest witness index in a tie. An absent last
    index means startup, which always exposes every fixed posting.
    """
    k = len(targets)
    if multi and p and last is not None and k > 1:
        other = max((i for i in range(k) if i != last), key=targets.__getitem__)
        if targets[other] > c:
            yield p, targets[other], other, k - 1
        else:
            p = Fraction(0)
    else:
        p = Fraction(0)
    chosen = max(range(k), key=targets.__getitem__)
    if p < 1:
        yield 1 - p, targets[chosen], chosen, k


def expected(instance, p=None):
    """Exact operation expectation by reverse evaluation of a policy DAG.
    State is lower bound, previous winning posting and whether the prior
    jump consumed at least two distinct values among old primary heads.
    """
    n, k = len(instance.primary), len(instance.fixed)
    p = probability(n, k) if p is None else Fraction(p)
    if p < 0 or p > 1:
        raise ValueError("invalid probability")
    start = (0, None, False)
    pending = [start]
    edges = {}
    while pending:
        state = pending.pop()
        if state in edges:
            continue
        threshold, last, multi = state
        heads = instance.heads(threshold)
        c = min(heads)
        transitions = []
        if c < inf:
            for chance, y, winner, paid in actions(instance.targets(c), c, last, multi, p):
                if y == c:
                    raise ValueError("supported primary center")
                child = None
                if y < inf:
                    moving = [h for h in heads if h < y]
                    paid += len(moving)
                    child = (y, winner, len(set(moving)) > 1)
                    pending.append(child)
                transitions.append((chance, paid, child))
        edges[state] = transitions
    values = {None: Fraction(0)}
    for state in sorted(edges, key=lambda v: v[0], reverse=True):
        values[state] = sum(
            (chance * (paid + values[child]) for chance, paid, child in edges[state]), Fraction(0)
        )
    return n + values[start]
