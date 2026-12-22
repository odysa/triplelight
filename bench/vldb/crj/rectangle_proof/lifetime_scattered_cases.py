"""Nominal fees on equal blocks of missing requests and a stretched sparse control."""
from collections import Counter

from .lifetime_chains_checks import _need
from .lifetime_scattered import Scattered
from .lifetime_shared import Allocation


def _replay(m, n, holes, costs, cells):
    first, tail = {}, {}
    for k, obj in enumerate(costs):
        for v in obj.triggers:
            first.setdefault(v, []).append(k)
        for s, owners in enumerate((obj.rows, obj.cols)):
            for i in owners:
                tail.setdefault((s, i), []).append(k)
    live = [len(obj.rows)+len(obj.cols) for obj in costs]
    paid = set()
    row, col = [-1]*m, [-1]*n
    price = peak = count = 0
    for i, j in cells:
        _need(j > row[i] and i > col[j] and (i, j) not in holes, "physical order")
        row[i], col[j] = j, i
        for k in first.get((i, j), ()):
            if k not in paid:
                price += costs[k].size
                paid.add(k)
        peak = max(peak, price)
        for s, v, x, end in ((0, i, j, n), (1, j, i, m)):
            if all(((v, t) if not s else (t, v)) in holes for t in range(x+1, end)):
                for k in tail.get((s, v), ()):
                    live[k] -= 1
                    if live[k] == 0:
                        price -= costs[k].size-costs[k].keep
        count += 1
    _need(count == m*n-len(holes) and not any(live), "missing events")
    return peak


def _panel(m, n, holes, costs, *, explicit=True):
    stats = Counter()
    d = Scattered(m, n, holes, costs, stats=stats)
    prices = d.prices()
    optimum = prices.exact()
    states, moves = prices.layout()
    sweep = Counter()
    order = prices.word(optimum, stats=sweep)
    _need(order is not None and not prices.possible(optimum-1), "budget range")
    if explicit:
        _need(_replay(m, n, holes, costs, d.expand(order)) == optimum, "wrong actual peak")
    return dict(m=m, n=n, fees=len(costs), peak=optimum, graph=stats,
                states=states, moves=moves, sweep=sweep, releases=len(order),
                expanded=m*n-len(holes) if explicit else 0), order


def _grouped(n, g):
    holes, fees = set(), []
    for i in range(n):
        holes.update((i, j) for j in range(g*(i//g), g*(i//g+1)))
        first = 0 if i >= g else g
        fees.append(Allocation(2192, 0, ((i, first),), (i,)))
        fees.append(Allocation(2192, 0, ((first, i),), (), (i,)))
        j = (i+g) % n
        fees.append(Allocation(5440, 0, ((i, j),), (i,), (j,)))
    result, _ = _panel(n, n, holes, fees)
    _need(result["graph"]["singletons"] == 2*g-2, "skipped terminals")
    _need(result["states"] == g*g and result["moves"] == 2*g*(g-1), "ideal count")
    return dict(group=g, **result)


def _stretch(shift):
    def move(i):
        return i if i < 32 else i+shift

    fees = []
    holes = {(move(i), move(j)) for i, j in (
        (8, 63), (8, 64), (9, 64), (54, 64), (62, 14), (63, 14),
        (63, 15), (63, 46), (19, 43), (20, 42), (37, 21), (43, 19))}
    for i in (8, 9, 18, 19, 20, 37, 43, 54, 62, 63):
        u, v = move(i), move(i-2)
        fees.append(Allocation(2192, 0, ((u, 0),), (u,)))
        fees.append(Allocation(5440, 0, ((u, v),), (u,), (v,)))
    for j in (12, 14, 15, 19, 21, 42, 43, 46, 63, 64):
        fees.append(Allocation(2192, 0, ((0, move(j)),), (), (move(j),)))
    return _panel(64+shift, 65+shift, holes, fees, explicit=not shift)


def cases():
    groups = [_grouped(64, g) for g in (1, 2, 4, 8, 16)]
    base, first = _stretch(0)
    large, second = _stretch(2**40-64)
    _need(first == second, "stretched order differs")
    for field in ("peak", "graph", "sweep", "states", "moves"):
        _need(base[field] == large[field], "stretched projection mismatch")
    return dict(blocks=groups, stretched=(base, large))
