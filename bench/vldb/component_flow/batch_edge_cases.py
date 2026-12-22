"""Negative posting witnesses for three kinds of boundary behavior."""

from itertools import product

from .batch import Cost, Oracle, direct
from .batch_cap import Capacity, fan, pieces
from .batch_cap_verify import run
from .batch_cases import parity
from .batch_edge import intersections, prices, verify
from .model import Instance
from .validate import prove


def plan(n, blocks):
    cuts = []
    cursor = 0
    for lo, hi in blocks:
        cuts.extend(range(cursor + 1, lo + 1))
        cuts.append(hi)
        cursor = hi
    return (*cuts, *range(cursor + 1, n + 1))


def paired(h, k, q):
    """All paired neighbors are ready while the reserve can hold h heads."""
    base = fan(h, q * h, q * h - 1)
    colors = [None] * base.n
    for i in range(q):
        colors[i * h], colors[(i + 1) * h - 1] = i % 2, 1 - i % 2
    data = parity(colors, k, q)
    cuts = plan(base.n, ((i * h - 1, i * h + 1) for i in range(1, q)))
    reference = Cost(base.n + q * (q + 1), k * ((q // 2) ** 2 + (q // 2 + 1) ** 2), False)
    online = Cost(base.n + 2 * q * q, k * q * q, False)
    return base, data, cuts, reference, online


def shifted(h, k, d, q, first, terminal):
    base = fan(h, h * 3, h - 1)
    lo = h - first
    cuts = base.augment(d).greedy()
    parts = intersections(cuts, lo, lo + h)
    primary = [[] for _ in range(base.n)]
    for j, (a, b) in enumerate(parts):
        for i in range(q):
            row = primary[a + i % min(b - a, 2)]
            if i != int(j == 0):
                row.append(4 * i)
            row.append(4 * i + 2)
    fixed = (tuple(range(1, 4 * (q + 1 - terminal), 4)),) + (tuple(range(3, 4 * (q + 1), 4)),) * (k - 1)
    data = Instance(tuple(map(tuple, primary)), fixed)
    comparison = plan(base.n, [(lo, lo + h)])
    m = len(parts)
    a = sum(b - a == 1 for a, b in parts)
    moves = q * (2 * m - a) - (m - a) - (first > 1) - m * terminal
    reference = Cost(base.n + q * m, k * q, False)
    online = Cost(base.n + moves, k * q * m, False)
    return base, data, comparison, reference, online


def coupled(h, k, d, q, terminal):
    """Leading singleton advances twice per pulse using a neighbor's x,y keys."""
    n = 2 * h + 1 + (h + 1) // 2
    ready = (h + 2,) * (h + 1) + (2 * h + 1,) + (n,) * (n - h - 2)
    base = Capacity(ready, h, 16, n * 16)
    cuts, _, targets, _, _ = verify(base, d)
    blocks = [(h - 2, h + 1), (h + 1, 2 * h + 1)]
    chi = pieces(h, d)
    e = 4 - h + (chi - 2) * d
    prove((*blocks[1], e) in targets and cuts[0:2] == (h, h + 2), "unexpected coupled shape")
    primary = [[] for _ in range(n)]
    for offset, (lo, hi) in enumerate(blocks):
        for a, b in intersections(cuts, lo, hi):
            shared = h <= a < h + 2
            for i in range(q):
                row = primary[a + i % min(b - a, 2)]
                x = 4 * (2 * i + offset)
                if shared or i:
                    row.append(x)
                row.append(x + (2 if shared else 4))
    fixed = (tuple(range(2, 8 * (q + 1), 8)),) + (tuple(range(6, 8 * (q + 1 - terminal), 8)),) * (k - 1)
    data = Instance(tuple(map(tuple, primary)), fixed)
    moves = q * (2 * chi + 5 - e) - (chi + 2 - e) - (chi - 1) * terminal
    reference = Cost(n + q * (2 + chi), k * q * 2, False)
    online = Cost(n + moves, k * q * (chi + 2), False)
    return base, data, plan(n, blocks), reference, online


def inspect(trial, d, limit):
    base, data, cuts, expected_ref, expected_g = trial
    online = base.augment(d)
    optimum, actual = run(base, online, data, online.greedy())
    comparison = Oracle(base, data).cost(cuts)
    prove(comparison == direct(base, data, cuts), "comparison direct check")
    prove(comparison == expected_ref, f"alignment {comparison} != {expected_ref}")
    prove(actual == expected_g, f"saturation {actual} != {expected_g}")
    prove(optimum.total <= comparison.total, "cheaper than optimum")
    prove(actual.total <= optimum.total * limit, "saturation price exceeded")
    return base.n, optimum, comparison, actual


def trials():
    for h in range(2, 10):
        for d, k, q in product(range(2, h + 1), (2, 3, 8), (2, 16, 64)):
            arms = prices(h, k, d)
            chi = pieces(h, d)
            u = h - 1 - (chi - 2) * d
            for name, price in arms.items():
                for terminal in (False, True):
                    if name == "pairing":
                        if terminal:
                            continue
                        trial = paired(h, k, q)
                    elif name == "coupled":
                        trial = coupled(h, k, d, q, terminal)
                    else:
                        first = {"ordinary": u + 1, "boundary": 1, "full": 2}[name]
                        trial = shifted(h, k, d, q, first, terminal)
                    key = (h, k, d, q, terminal)
                    yield name, key, (price, *inspect(trial, d, max(arms.values())))
