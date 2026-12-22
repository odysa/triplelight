"""Joint prefix construction for h=4, k=3, d=2, using q² pulse scales."""

from itertools import product

from .batch import Cost
from .batch_cap import Capacity, tail
from .batch_edge_cases import plan
from .batch_sponsor_cases import outward, shared
from .model import Instance
from .validate import prove

N = 32
LENGTHS = ((2, 3, 4), (10, 13, 18), (2, 2, 2), (2, 3, 3))


def representative(s):
    if s < 3:
        return s, 0
    return 3 + (s - 3) % 4, (s - 3) // 4


def margin(d, y, z, s):
    """Limiting margin, scaled by eleven."""
    if s == 13:
        return 31 * d - 52 * y + 24 * z
    row = (
        0,
        31 * d - 11 * y,
        20 * y - 11 * z - 5 * d,
        20 * y + 9 * z - 41 * d,
        31 * d - 52 * y + 29 * z,
        31 * d + 20 * y - 23 * z,
        -5 * d + 20 * y - 3 * z,
    )
    r, full = representative(s)
    return row[r] + 8 * z * full


def alignment(b, s, at):
    """Work back in fours from the first owner of the interleaving pair."""
    if not at:
        return [(b - 2, b + 1), *((i, i + 4) for i in range(b + 1, b + 13, 4))]
    r, _ = representative(s)
    donors = (2, 2, 1, 0, 2, 2, 1)[r]
    earliest = b - donors
    end = b + s + 1
    blocks = [(at, at + 4)]
    while earliest < end:
        start = max(earliest, end - 4)
        blocks.append((start, end))
        end = start
    return list(reversed(blocks))


def bills(d, y, z, s, parts, early, pulses):
    waits = (y if s else 0) + z * max(s - 1, 0)
    fixed = early + d + waits + (2 + len(parts)) * pulses
    moves = early + 2 * d - 1 + waits + 4 * pulses - (s != 13)
    moves += sum(pulses if size == 1 else 2 * pulses - 1 for size in parts)
    actual = Cost(N + moves, 3 * fixed, False)

    r, extra = representative(s)
    turns = (d, y, d // 2 + z, d + z, y + z, 2 * z, d // 2 + 2 * z)[r] + z * extra
    if s == 13:
        turns = y + 3 * z
    assigned = early + d + waits + (2 + len(parts)) * pulses
    comparison = Cost(N + assigned, 3 * (early + turns + pulses), False)
    correction = 13 * (N + 4 * early) + 11 * (1 + (s != 13) + parts.count(2))
    adjusted = margin(d, y, z, s) + (9 * pulses if len(parts) == 3 else 0)
    prove(11 * actual.total - 24 * comparison.total == adjusted - correction, "margin arithmetic")
    return actual, comparison, adjusted


def replies():
    yield 4, 0, 0, 0, (), 0
    for t, first in product(range(4), range(2, 5)):
        yield t, first, 13, 0, (), 0
        for s, second in product(range(13), range(2, 5)):
            for parts in ((1, 2), (2, 1), (1, 1, 1)):
                for extra in range(3 - parts[-1]):
                    yield t, first, s, second, parts, extra


def sample(q, choice):
    t, first, s, second, parts, extra = choice
    d, y, z = (i * q * q for i in LENGTHS[0])
    fixed = (tuple(range(2, 8 * (z + 1), 8)),) + (tuple(range(6, 8 * (z + 1), 8)),) * 2
    owners = [[] for _ in range(N)]
    cuts = list(range(1, t + 1))
    for j in range(t):
        owners[j] = list(range(0, 8 * q, 8))
    if first:
        b = t + first
        cuts.extend(range(b, b + s + 1))
        outward(owners, b - 2, 2, d, False)
        for j in range(s):
            shared(owners, b + j, y if j == 0 else z, False)
        at, pulses = 0, 0
        if second:
            at = b + s + second - 1
            pulses = (d, y, z)[min(s, 2)]
            shared(owners, b + s, pulses, False)
            shared(owners, at, pulses, True)
            cuts.append(at + 1)
        drop = cuts[-1]
        for length in parts:
            outward(owners, cuts[-1], length, pulses, True)
            cuts.append(cuts[-1] + length)
        cuts[-1] += extra
        blocks = alignment(b, s, at)
        prices = bills(d, y, z, s, parts, t * q, pulses)
    else:
        drop = 4
        blocks = [(0, 4)]
        prices = Cost(N + 4 * q, 12 * q, False), Cost(N + 4 * q, 3 * q, False), 8 * q

    ready = tuple(i + 4 if i < drop else N for i in range(N))
    base = Capacity(ready, 4, 16, N * 16)
    cuts.extend(tail(base.augment(2), cuts[-1]))
    data = Instance(tuple(map(tuple, owners)), fixed)
    return base, data, tuple(cuts), plan(N, blocks), prices
