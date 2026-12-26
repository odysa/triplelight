"""Exact two-prefix stopping game. Use only ranks already justified by the observations."""

from dataclasses import dataclass
from fractions import Fraction as Q
from itertools import accumulate

from .graph import natural, require


def _deltas(ranks):
    return tuple(b - a for a, b in zip((0,) + ranks, ranks))


@dataclass(frozen=True)
class Game:
    """The first differing paid cell and the successful one-side bill at each level."""

    reveal: tuple
    finish: tuple

    def __post_init__(self):
        require(isinstance(self.reveal, tuple) and isinstance(self.finish, tuple), "tuple inputs")
        require(self.reveal and len(self.reveal) == len(self.finish), "rank lengths")
        for d, cost in zip(self.reveal, self.finish):
            require(natural(d) and natural(cost) and 0 < d <= cost, "invalid observation costs")
        require(min(self.delta) > 0 and min(_deltas(self.finish)) >= 0, "rank order")

    @property
    def delta(self):
        return _deltas(self.reveal)


@dataclass(frozen=True)
class Value:
    deterministic: Q
    randomized: Q
    # Each rank gap is billed to a world at this index or later.
    # The length of the transfer vector is the critical prefix.
    transfer: tuple
    # Each (probability, tuple of inclusive block ends) also takes one fair orientation coin.
    lottery: tuple


def prior(game, value):
    """The fixed lower-bound prior, returned as per-arm probabilities."""
    weights = [0] * len(game.reveal)
    for gap, chosen in zip(game.delta, value.transfer):
        weights[chosen] += gap * game.finish[chosen]
    total = 2 * sum(weights)
    return tuple(Q(weight, total) for weight in weights)


def _cap(game, bounds):
    """Clip the nondecreasing target waits to the required total mass."""
    remaining = Q(game.reveal[-1] ** 2, 2)
    width = game.reveal[-1]
    for delta, bound in zip(game.delta, bounds):
        wait = min(bound, remaining / width)
        yield delta * wait
        remaining -= delta * wait
        width -= delta
    require(remaining == 0, "infeasible endpoint")


def _blocks(game, bounds):
    """Decompose the waits into at most n nested contiguous partitions."""
    d = (0,) + game.reveal
    slack = [0] + [2 * w - x * x for w, x in zip(accumulate(_cap(game, bounds)), game.reveal)]
    require(min(slack) >= 0 and slack[-1] == 0, "infeasible prefixes")
    mass = Q(1)
    while mass:
        cuts = tuple(t for t, s in enumerate(slack) if s == 0)
        if len(cuts) == len(d):
            yield mass, cuts[1:]
            return
        contribution = {}
        for start, end in zip(cuts, cuts[1:]):
            for t in range(start + 1, end):
                contribution[t] = (d[t] - d[start]) * (d[end] - d[t])
        step = min(slack[t] / x for t, x in contribution.items())
        require(0 < step <= mass, "invalid lottery coefficient")
        yield step, cuts[1:]
        for t, x in contribution.items():
            slack[t] -= step * x
        mass -= step


def _charge(game, own, transfer):
    """Worst prefix after transferring each target's charge to a later probe."""
    bill = mass = 0
    gaps = game.delta
    winner, end = Q(0), 0
    for t, j in enumerate(transfer):
        bill += gaps[t] * own[j]
        mass += gaps[t] * game.finish[j]
        ratio = Q(2 * bill + game.reveal[t] ** 2, 2 * mass)
        if ratio > winner:
            winner, end = ratio, t + 1
    return winner, transfer[:end]


def solve(game, own=None):
    """Return an exact lower prior and matching lottery on the two short-arm options.

    'own' is the paid stopping work on a discovered arm, defaulting to its
    reference denominator. An extra positive alternative is treated separately.
    """
    if own is None:
        own = game.finish
    n = len(game.finish)
    require(isinstance(own, tuple) and len(own) == n and
            all(natural(c) and c >= d for d, c in zip(game.reveal, own)), "stopping work")
    det = max(Q(d + b, c) for d, b, c in zip(game.reveal, own, game.finish))
    ratio, transfer = _charge(game, own, tuple(range(n)))
    # At a fixed ratio, use the tightest bound at or after every rank.
    # Each pair of affine bounds can exchange order only once as ratio increases.
    for _ in range(n * n + 2):
        bounds = [ratio * c - b for c, b in zip(game.finish, own)]
        destinations = list(range(n))
        for i in reversed(range(n - 1)):
            if bounds[i] > bounds[i + 1]:
                bounds[i] = bounds[i + 1]
                destinations[i] = destinations[i + 1]
        lower, targets = _charge(game, own, tuple(destinations))
        if lower <= ratio:
            return Value(det, ratio, transfer, tuple(_blocks(game, bounds)))
        ratio, transfer = lower, targets
    raise ValueError("too many changes of minimizing affine bound")


def four_blocks(game, guards):
    """Closed form only for the complete 1..N cycle family."""
    require(natural(guards), "guard count")
    n, c = len(game.reveal), 4 * guards + 2
    require(game.finish == tuple(c * i for i in range(1, n + 1)), "not consecutive")
    require(game.reveal == (guards + 1,) + tuple(c * i + 1 for i in range(1, n)),
            "wrong reveal geometry")
    if n == 1:
        return ((Q(1), (1,)),)
    end = game.reveal[-1]
    gap = end - game.reveal[0]
    v = Q(end ** 2, c * (c * n * (n + 1) - 2 * (5 * guards + 1)))
    first = (2 * v * c - game.reveal[0]) / gap
    third = v * guards / gap
    second = 1 - first - third - v
    probabilities = {}
    for t, weight in ((0, first), (1, second), (2, third), (n, v)):
        require(weight >= 0, "negative coefficient")
        cuts = tuple(range(1, min(n, t + 1))) + (n,)
        if weight:
            probabilities[cuts] = probabilities.get(cuts, 0) + weight
    return tuple((weight, cuts) for cuts, weight in probabilities.items())
