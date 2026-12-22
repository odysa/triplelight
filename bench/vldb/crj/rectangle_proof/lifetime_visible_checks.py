"""Partner-level audit and lower games for partially visible sharing."""
from collections import Counter
from itertools import product
import json
from random import Random

from .lifetime_order_checks import _orders
from .lifetime_release import pairs
from .lifetime_shared import Allocation, Shared
from .lifetime_shared_cases import _matching
from .lifetime_shared_checks import _indices, _peak, _profile, _subsets
from .lifetime_visible import Ticket, schedule


_MODES = ("exposed", "blind", "priced", "rounded")


def _need(ok, what):
    if not ok:
        raise ArithmeticError(what)


def _play(m, n, objects, opt, stats, tie, mode):
    # The simulator may inspect hidden owners, triggers and optimum. The
    # scheduler sees only the Ticket messages at each actual purchase/drop.
    owners = [(max(t.rows, default=-1), max(t.cols, default=-1)) for t in objects]
    tickets, history, at = {}, [], {}
    delivery = delta = error = 0
    blind = mode != "exposed"

    asked = {}

    def quote(i, j):
        nonlocal error
        _need((i, j) not in asked, "a repeated quote")
        asked[i, j] = {k for k, t in enumerate(objects)
                       if k not in at and (i, j) in t.triggers}
        exact = sum(objects[k].size for k in asked[i, j])
        amount = exact if mode == "priced" else exact//3*3
        error = max(error, exact-amount)
        stats["quotes"] += 1
        return amount

    def pending(x, y, arm, base, left, right):
        old = history[:-1]
        trial = [left, right]
        cells = ((x, sum(a == x for a, _ in old)), (sum(b == y for _, b in old), y))
        for side, cell in enumerate(cells):
            for k in asked.get(cell, ()):
                if k in at and at[k] != history[-1]:
                    u, v = at[k]
                    _need(u > x if not side else v > y, "stale quote counted twice")
                    stats["overlap_items"] += 1
                trial[side] += objects[k].size
        _need(base+min(trial) <= opt, "queued lower bound")
        _need(trial[arm] <= min(trial)+error, "chosen queued price")
        _need(history[-1] in asked, "consumed without a quote")

    def allowance():
        return delta if mode == "blind" else error

    def commit(i, j, arm):
        nonlocal delivery
        history.append((i, j))
        buys, changes = [], []
        delivery = 0
        for k, t in enumerate(objects):
            r, c = owners[k]
            if k not in at and (i, j) in t.triggers:
                at[k] = (i, j)
                local = arm == 0 and r >= i or arm == 1 and c >= j
                buys.append(Ticket(t.size, local and not blind))
                delivery += t.size
                tickets[k] = buys[-1]
            if k not in at:
                continue
            ticket = tickets[k]
            end_r = j == n-1 and r == i
            end_c = i == m-1 and c == j
            complete = (end_r and (c < 0 or (m-1, c) in history) or
                        end_c and (r < 0 or (r, n-1) in history))
            refund = t.size-t.keep if complete else 0
            if refund:
                changes.append((ticket, refund))
                stats["updates"] += 1
        return buys, changes

    def audit(x, y, i, j, arm, left, right, live):
        nonlocal delta, error
        full, ext, delayed = [0, 0], [0, 0], [0, 0]
        base = 0
        delta = max(delta, delivery)
        for k, (u, v) in at.items():
            r, c = owners[k]
            t = objects[k]
            amount = t.keep if r < x and c < y else t.size
            if u <= x and v <= y:
                base += amount
                continue
            side = int(u > x)
            _need((v > y) != (u > x), "escaped arm")
            full[side] += amount
            if blind or (u < x or r < x if side == 0 else v < y or c < y):
                if (u, v) != (i, j):
                    ext[side] += amount
            if (u < x <= r and c < y if side == 0 else v < y <= c and r < x):
                delayed[side] += t.size-t.keep
        if mode == "exposed" and arm >= 0:
            error = max(error, delayed[1-arm])
            stats["delayed"] += int(delayed[1-arm] > 0)
            _need(delayed[1-arm] <= opt, "delayed exposure")
        if arm >= 0 and mode in ("priced", "rounded"):
            pending(x, y, arm, base, left, right)
        _need(ext == [left, right], "incremental ledger")
        _need(live == base+sum(full), "paid before refund")
        _need(base+min(full) <= opt, "first release")
        _need(max(full) <= opt+allowance(), "individual liability")
        stats["partial_both"] += int(min(full) > 0)
        stats["forced"] += int(arm < 0)

    peak = schedule(m, n, commit, tie=tie, blind=blind, audit=audit,
                    quote=quote if mode in ("priced", "rounded") else None)
    plan = _indices(m, n, history)
    _need(_peak(plan, objects) == peak, "interval replay")
    _need(opt <= peak <= 2*opt+allowance(), "online peak")
    stats[mode] += 1
    stats["charged_steps"] += m*n
    return peak


def _compare(m, n, objects, plans, stats):
    opt = min(_peak(p, objects) for p in plans)
    stats["orders"] += len(plans)
    stats["profiles"] += 1
    for mode, tie in product(_MODES, (0, 1)):
        peak = _play(m, n, objects, opt, stats, tie, mode)
        if opt and mode != "rounded" and peak == (2+(mode == "blind"))*opt:
            stats["sharp_"+mode] += 1


def _profiles():
    stats = Counter()
    for m, n in product((1, 2), repeat=2):
        plans = [_indices(m, n, p) for p in _orders(m, n)]
        shapes = []
        for rows in _subsets(range(m)):
            for cols in _subsets(range(n)):
                cells = [(i, j) for i in range(m) for j in range(n)
                         if i <= max(rows, default=-1) or j <= max(cols, default=-1)]
                for visits in _subsets(cells)[1:]:
                    shapes.append((visits, rows, cols))
        _compare(m, n, (), plans, stats)
        for a, b in product(shapes, repeat=2):
            _compare(m, n, [Allocation(1, 0, *a), Allocation(2, 1, *b)], plans, stats)

    random = Random(1807)
    for m, n in ((1, 7), (7, 1), (2, 4), (4, 2), (3, 3), (3, 4), (4, 3), (4, 4)):
        plans = [_indices(m, n, p) for p in _orders(m, n)]
        for _ in range(8 if m*n == 16 else 80):
            blocks = list(_profile(m, n, random))
            blocks.extend(_profile(m, n, random))
            _compare(m, n, blocks, plans, stats)
    return stats


def _owners():
    stats = Counter()
    cells = list(product(range(3), repeat=2))
    plans = [_indices(3, 3, p) for p in _orders(3, 3)]
    for flags in product(range(3), repeat=9):
        objects = [Allocation(1, 0, (cell,), (cell[0],) if f == 1 else (),
                              (cell[1],) if f == 2 else ())
                   for cell, f in zip(cells, flags, strict=True) if f]
        _compare(3, 3, objects, plans, stats)
    return stats


def _trap(n, direction):
    cells = [(0, 1), (1, 0)]
    if n == 3:
        cells.append((0, 2) if direction == 0 else (2, 0))
    return [Allocation(1, 0, ((i, j),), () if direction == 0 else (i,),
                       (j,) if direction == 0 else ()) for i, j in cells]


def _blocks(n, lengths=5):
    tested = 0
    for count in range(1, lengths+1):
        labels = list(product((0, 1), repeat=count))
        width = count*n
        paths = {}
        for guess in labels:
            word = "".join(("r"*n+"c"*n if d else "c"*n+"r"*n) for d in guess)
            paths[guess] = _indices(width, width, pairs(word))
        for truth in labels:
            objects = []
            for k, bit in enumerate(truth):
                offset = k*n
                for t in _trap(n, bit):
                    cells = tuple((i+offset, j+offset) for i, j in t.triggers)
                    objects.append(Allocation(t.size, t.keep, cells,
                                              tuple(i+offset for i in t.rows),
                                              tuple(j+offset for j in t.cols)))
            for guess, p in paths.items():
                _need(_peak(p, objects) == (1 if guess == truth else n), "block expansion")
                tested += 1
    return tested


def _late():
    # A ticket arriving at (0,2) waits for row 1. The first post-promotion
    # column extension is deliberately cheaper by one, so ties are immaterial.
    prices = []
    plans = [_indices(4, 3, p) for p in _orders(4, 3)]
    for size in (2, 3, 10, 100, 1000):
        objects = [Allocation(size, 0, ((0, 2),), (1,)),
                   Allocation(size-1, 0, ((2, 0),), (2,)),
                   Allocation(size, 0, ((3, 0),), (3,))]
        opt = min(_peak(p, objects) for p in plans)
        stats = Counter()
        peak = _play(4, 3, objects, opt, stats, 0, "exposed")
        _need(peak == 3*size-1 and opt == size, "late owner")
        prices.append(dict(size=size, opt=opt, exposed=peak))
    return prices


def _games():
    games = []
    for n in (2, 3):
        plans = [_indices(n, n, p) for p in _orders(n, n)]
        traps = [_trap(n, d) for d in (0, 1)]
        heights = [tuple(_peak(p, t) for t in traps) for p in plans]
        for (at, _, _, _), pair in zip(plans, heights, strict=True):
            d = int(at[0, n-1] > at[n-1, 0])
            _need(pair[d] == n, "a lower-bound learner escapes")
        _need(all(min(h) == 1 for h in zip(*heights, strict=True)), "comparator")
        games.append(dict(n=n, orders=len(plans), worst=n, opt=1, blocked=_blocks(n)))
    return games


def _controls():
    out = []
    profiles = (([2, 3, 1, 0], 0, 71014), ([0, 1, 2, 5, 7, 6, 4, 3], 0, 78958),
                (range(32), 0, 189342), (range(32), 3216, 282774))
    for mask, keep, fixed in profiles:
        n = len(mask)
        objects = list(_matching(mask, 2192+keep, keep, 5440))
        opt = Shared(n, n, objects).exact()
        values = {mode: [_play(n, n, objects, opt, Counter(), tie, mode)+fixed
                         for tie in (0, 1)] for mode in _MODES}
        out.append(dict(n=n, keep=keep, opt=opt+fixed, **values))
    return out


if __name__ == "__main__":
    print(json.dumps(dict(games=_games(), late=_late(), archived=_controls(), general=_profiles(),
                          private=_owners()), indent=2))
