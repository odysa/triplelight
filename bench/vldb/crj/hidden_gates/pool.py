"""Exact prices when b free inspections each expose at most one alternative.

x counts uninspected forward gates. A lottery chooses r = n - b - x
reverse gates. q[i] = Pr[x >= i], including sentinels q[0] and q[t+1].
"""
from dataclasses import dataclass
from fractions import Fraction as F
from itertools import accumulate, pairwise


def gate(f, r):
    return f.reveal - 4 * (f.n - r) if r else 0


@dataclass(frozen=True)
class Solution:
    deterministic: F
    randomized: F
    prior: tuple
    q: tuple
    rank: F
    cumulative: tuple


def _prices(ordinary, charges):
    """Pool adjacent increasing savings per unit of rank charge."""
    blocks = []
    for i, weight in enumerate(charges, 1):
        saving = ordinary[-i] - ordinary[-i - 1]
        while blocks and blocks[-1][1] * weight <= saving * blocks[-1][2]:
            _, value, amount = blocks.pop()
            saving += value
            weight += amount
        blocks.append((i, saving, weight))
    return [(i, value / weight) for i, value, weight in blocks]


def _rational(x):
    if type(x) not in (int, F):
        raise ValueError("an integer or exact fraction is required")
    return F(x)


def ranked(ordinary, charges, b, scale=1):
    """Return primal and dual distributions for the rank game in RANKS.md.

    ordinary[r] is excess on the ordinary input after r reverse splices.
    Alternative excess at positive rank i is scale * charges[i-1].
    There are len(charges) + b alternatives.
    """
    ordinary = tuple(map(_rational, ordinary))
    charges = tuple(map(_rational, charges))
    g = _rational(scale)
    t = len(charges)
    if type(b) is not int or b < 0 or t + b == 0 or g <= 0:
        raise ValueError("expected a nonempty family, nonnegative b and positive scale")
    if len(ordinary) != t + 1 or ordinary[0] or any(a >= z for a, z in pairwise(ordinary)):
        raise ValueError("ordinary excesses must increase strictly from zero through rank t")
    if t and (charges[0] <= 0 or any(a > z for a, z in pairwise(charges))):
        raise ValueError("rank charges must be positive and nondecreasing")
    total = tuple(accumulate(charges, initial=F(0)))
    deterministic = 1 + min(max(a, g * w) for a, w in zip(ordinary, (*reversed(charges), 0), strict=True))
    if not t:
        return Solution(deterministic, F(1), (F(1),) + (F(0),) * b, (F(1), F(0)), F(0), total)

    prices = _prices(ordinary, charges)
    drops = [(i, rate - next_rate)
             for (i, rate), (_, next_rate) in pairwise([*prices, (t, 0)])]
    intercept = ordinary[-1]
    slope = g + sum(delta * (i + b) for i, delta in drops)
    active = []
    for i, delta in drops:
        if intercept / slope > total[i] / (i + b):
            intercept -= delta * total[i]
            slope -= delta * (i + b)
        else:
            active.append((i, delta))
    y = intercept / slope

    # Chord slopes of min(W_i, y(i+b)) in cumulative charge coordinates.
    q = [F(1)]
    last, amount = 0, 0
    for i, _ in prices:
        target = min(total[i], y * (i + b))
        rate = (target - amount) / (total[i] - total[last])
        q.extend([rate] * (i - last))
        amount, last = target, i
    q.append(F(0))

    # Each active suffix contributes its drop to every corresponding
    # alternative. Put the ordinary graph first, then faults 0 through n-1.
    jumps = [F(0)] * (t + b)
    for i, delta in active:
        jumps[t - i] += delta
    prior = [g / slope]
    running = 0
    for jump in jumps:
        running += jump
        prior.append(running / slope)
    if sum(prior) != 1 or min(prior) < 0 or any(u < v for u, v in pairwise(q)):
        raise ArithmeticError("invalid primal or dual distribution")
    return Solution(deterministic, 1 + g * y, tuple(prior), tuple(q), y, total)


def _family(f, b, charge, scale):
    if type(b) is not int or not 0 <= b <= f.n or f.short < 4 * f.n - 1:
        raise ValueError("expected 0 <= b <= n and L >= 4n - 1")
    t = f.n - b
    ordinary = (F(gate(f, r), f.cells) for r in range(t + 1))
    return ranked(ordinary, map(charge, range(1, t + 1)), b, scale)


def solve(f, b):
    return _family(f, b, lambda i: i, F(f.gate, f.short))


def shared(f, b):
    return _family(f, b, lambda i: f.common + 6 * i, F(1, f.short))
