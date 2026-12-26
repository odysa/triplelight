"""Exact robust prices with b free adjacency observations.

x counts uninspected forward gates. A lottery chooses r = n - b - x
reverse gates. q[i] = Pr[x >= i], including sentinels q[0] and q[t+1].
"""
from dataclasses import dataclass
from fractions import Fraction as F


def triangle(j):
    return j * (j + 1) // 2


def gate(f, r):
    return f.reveal - 4 * (f.n - r) if r else 0


@dataclass(frozen=True)
class Solution:
    deterministic: F
    randomized: F
    prior: tuple
    q: tuple
    rank: F


def _prices(f, t):
    """Pool adjacent increasing rewards per unit rank into nonincreasing blocks."""
    blocks = []
    for i in range(1, t + 1):
        saving = gate(f, t - i + 1) - gate(f, t - i)
        weight = i
        while blocks and blocks[-1][1] * weight <= saving * blocks[-1][2]:
            _, value, amount = blocks.pop()
            saving += value
            weight += amount
        blocks.append((i, saving, weight))
    return [(i, F(value, weight * f.cells)) for i, value, weight in blocks]


def solve(f, b):
    if type(b) is not int or not 0 <= b <= f.n or f.short < 4 * f.n - 1:
        raise ValueError("expected 0 <= b <= n and L >= 4n - 1")
    t = f.n - b
    g = F(f.gate, f.short)
    deterministic = 1 + min(max(F(gate(f, r), f.cells), g * (t - r)) for r in range(t + 1))
    if not t:
        return Solution(deterministic, F(1), (F(1),) + (F(0),) * b, (F(1), F(0)), F(0))

    prices = _prices(f, t)
    drops = [(i, rate - next_rate)
             for (i, rate), (_, next_rate) in zip(prices, prices[1:] + [(t, 0)], strict=True)]
    intercept = F(gate(f, t), f.cells)
    slope = g + sum(delta * (i + b) for i, delta in drops)
    active = []
    for i, delta in drops:
        if intercept / slope > F(triangle(i), i + b):
            intercept -= delta * triangle(i)
            slope -= delta * (i + b)
        else:
            active.append((i, delta))
    y = intercept / slope

    # Chord slopes of min(T_i, y(i+b)) in triangular coordinates.
    q = [F(1)]
    last, amount = 0, 0
    for i, _ in prices:
        target = min(triangle(i), y * (i + b))
        rate = F(target - amount, triangle(i) - triangle(last))
        q.extend([rate] * (i - last))
        amount, last = target, i
    q.append(F(0))

    # Each active suffix contributes its drop to every corresponding
    # alternative. Put the ordinary graph first, then faults 0 through n-1.
    jumps = [F(0)] * f.n
    for i, delta in active:
        jumps[t - i] += delta
    prior = [g / slope]
    running = 0
    for jump in jumps:
        running += jump
        prior.append(running / slope)
    if sum(prior) != 1 or min(prior) < 0 or sorted(q, reverse=True) != q:
        raise ArithmeticError("invalid primal or dual distribution")
    return Solution(deterministic, 1 + g * y, tuple(prior), tuple(q), y)
