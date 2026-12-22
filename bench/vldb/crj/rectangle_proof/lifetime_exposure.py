"""Adversarial arm discounts with one exposed clock, charging real requests."""
from collections import Counter
from functools import lru_cache
from itertools import combinations, product
import json
from random import Random

from .lifetime_sparse import Demand, Profile, run


def _active(profile, h, state):
    """Recompute observed prefixes directly from two strips, also before release."""
    x, y, r, c = state
    d = profile.support
    a = [0]*len(d.rows)
    b = [0]*len(d.cols)
    live = 0
    for (i, j), (u, v) in profile.steps.items():
        if not (i < x or j < y or i == x and j < r or j == y and i < c):
            continue
        a[i] += u
        b[j] += v
        live += u+v
    ar, br = profile.rest
    row = sum(ar[:x])+sum(b[y+1:])
    col = sum(br[:y])+sum(a[x+1:])
    live -= sum(a[:x])+sum(b[:y])-sum(ar[:x])-sum(br[:y])
    if live != a[x]+b[y]+row+col:
        raise ArithmeticError("shadow totals")
    return a[x], b[y], row, col, b[h], live


def _drop(state, m, n):
    """The next horizontal and vertical tips are exclusive."""
    x, y, r, c = state
    if r == n and c == m:
        return None
    if r == n:
        x += 1
        r = y+int(c > x)
    elif c == m:
        y += 1
        c = x+int(r > y)
    return x, y, r, c


def _next(profile, h, state, counts):
    x, y, r, c = state
    if (r == y) != (c == x):
        raise ArithmeticError("inconsistent corner")
    if r == y:
        yield x, y, r+1, c+1
        return
    _, _, s, t, v, _ = _active(profile, h, state)
    can_row = s-int(y < h)*v <= t
    can_col = t-int(y > h)*profile.rest[1][h] <= s
    counts["both"] += int(can_row and can_col)
    if can_row:
        yield x, y, r+1, c
    if can_col:
        yield x, y, r, c+1


def _check(profile, h):
    d = profile.support
    m, n = len(d.rows), len(d.cols)
    if d.cols[h] != list(range(m-1)) or not (0 < h < n-1):
        raise ValueError("need exactly one missing last-row partner in the special column")
    if any(line[-1] != n-1 for line in d.rows) or m-2 not in d.cols[h+1]:
        raise ValueError("need the final column and the neighbor of the early release")
    if d.rows[-1] != [j for j in range(n) if j != h]:
        raise ValueError("need every other last-row position")
    p = profile.oracle()
    dense = profile.lifted()
    original = run(d, profile.pay, 0)["actual"]
    bypass = run(d, profile.pay, 0, bypass=(1, h))["actual"]
    counts = Counter(cases=1, opt=p, original=original, bypass=bypass, columns=_columns(profile, p))
    v_drop = profile.fees[1][h]-profile.rest[1][h]

    def audit(before, after):
        x, y, _, c = after
        a, b, s, t, fee, price = _active(profile, h, after)
        ai, bj = dense.rows[x][y], dense.columns[y][x]
        arm, other = s+a-ai, t+b-bj
        if max(arm, other) > 2*p or y <= h and arm-int(y < h)*fee > p:
            raise ArithmeticError(("arm", profile.steps, before, after, a, b, s, t, p))
        if ai+bj+min(arm, other) > p:
            counts["split"] += 1
            tail = sum(profile.rest[1][:y])
            if y > h:
                raise ArithmeticError("unguarded split")
            if c == m or y:
                tail += dense.rows[m-1][y-int(c < m)]
            # Column y's final increment belongs to the outer row, except at h.
            end = profile.steps[m-1, y][1] if c == m and y < h else 0
            inner = ai+b+t+int(y < h)*fee-tail-end
            if max(inner, tail+end) > p:
                raise ArithmeticError(("split", profile.steps, before, after, p, inner, tail, end))
        if price > 3*p:
            raise ArithmeticError("virtual price")
        counts["transitions"] += 1
        end_i, end_j = m-2, h
        a0, b0, r0, c0 = before
        dropped = (end_i < a0 or end_j < b0 or end_i == a0 and end_j < r0
                   or end_j == b0 and end_i < c0)
        return price-v_drop*int(dropped and y <= h)

    @lru_cache(None)
    def play(state):
        if state is None:
            return 0, 0
        counts["states"] += 1
        outcomes = []
        for expanded in _next(profile, h, state, counts):
            later = _drop(expanded, m, n)
            best, worst = play(later)
            charge = audit(state, expanded)
            outcomes.append((max(best, charge), max(worst, charge)))
        return min(x[0] for x in outcomes), max(x[1] for x in outcomes)

    low, high = play((0, 0, 0, 0))
    play.cache_clear()
    if not p <= low <= min(original, bypass) <= max(original, bypass) <= high <= 3*p:
        raise ArithmeticError(("score range", p, low, original, bypass, high))
    counts.update(best=low, worst=high, costlier=int(original > 2*p))
    return counts


def trap(k):
    """Even arbitrary online discounts and arbitrary ties yield one price."""
    d = Demand(3, 4, (p for p in product(range(3), range(4)) if p != (2, 2)))
    fees = dict.fromkeys(d.positions(), (0, 0))
    fees.update({(0, 1): (0, 1), (0, 2): (0, k), (0, 3): (k, 0), (2, 0): (k+1, 0)})
    profile = Profile(d, fees, ((0,)*3, (0,)*4))
    counts = _check(profile, 2)
    if counts["best"] != counts["worst"] or counts["best"] != 3*k+2 or counts["opt"] != k+2:
        raise ArithmeticError("three-price family")
    return counts


def _cases():
    rng = Random(893)
    for m, n in product(range(2, 5), range(3, 5)):
        for h in range(1, n-1):
            inside = [v for v in product(range(m-1), range(n-1))
                      if v[1] != h and v != (m-2, h+1)]
            fixed = set(product(range(m), range(n)))-set(inside)-{(m-1, h)}
            for mask in range(1 << len(inside)):
                cells = sorted(fixed | {p for t, p in enumerate(inside) if mask >> t & 1})
                d = Demand(m, n, cells)
                for mode in range(4):
                    entries = {p: (rng.randrange(5), rng.randrange(5)) for p in cells}
                    if mode > 1:
                        keys = [rng.choice(cells) for _ in range(4)]
                        entries = {p: (0, 0) for p in cells}
                        for p in keys:
                            entries[p] = rng.choice(((100, 0), (0, 99), (0, 1)))
                    rest = [0]*m, [0]*n
                    if mode % 2:
                        p = Profile(d, entries, rest)
                        for side, fees in zip(rest, p.fees, strict=True):
                            for i, amount in enumerate(fees):
                                side[i] = rng.randrange(amount+1)
                    yield Profile(d, entries, rest), h


def _columns(profile, p):
    """Charge each completed column residue to its own terminal row."""
    d = profile.support
    row = [0]*len(d.rows)
    held = [0]*len(d.rows)
    done = peak = width = 0
    for j, partners in enumerate(d.cols):
        span = sum(line[0] <= j <= line[-1] for line in d.rows)
        width = max(width, span)
        b = 0
        for i in partners:
            a, y, ra, rb, da, _ = profile.pay(i, j)
            b += y
            row[i] += a
            if held[i]+row[i]+b > p:
                raise ArithmeticError("row bucket lower bound")
            charge = sum(row)+sum(held)+b
            peak = max(peak, charge)
            if charge > done+span*p:
                raise ArithmeticError("completed column price")
            row[i] -= da
            if i == partners[-1]:
                held[i] += rb
            if d.rows[i][-1] == j:
                done += held[i]+ra
                if done > p:
                    raise ArithmeticError("retention lower bound")
    constant = min(len(d.rows), width+int(done > 0))
    if not p <= peak <= constant*p:
        raise ArithmeticError("width price")
    return peak


def _cross():
    """Keep the failure obtained by forgetting the required neighbor (1,2)."""
    d = Demand(3, 4, (p for p in product(range(3), range(4)) if p not in ((2, 1), (1, 2))))
    fees = dict.fromkeys(d.positions(), (0, 0))
    fees[0, 2] = 0, 1
    fees[1, 1] = 1, 0
    profile = Profile(d, fees, ((0,)*3, (0,)*4))
    box = (1, 2, 3, 2)
    paid, active = profile.oracle(), _active(profile, 1, box)[-1]
    if paid != 1 or active != 2 or d.exposed(d.cols) != [1, 2]:
        raise ArithmeticError("missing terminal link")
    return dict(opt=paid, base=active, exposed=d.exposed(d.cols))


def _width_cases():
    totals = Counter()
    for m in range(1, 5):
        for n in range(1, 5):
            cells = list(product(range(m), range(n)))
            if m*n > 10:
                continue
            for mask in range(1, 1 << len(cells)):
                selected = [p for i, p in enumerate(cells) if mask >> i & 1]
                if any(len(set(side)) != size for side, size in zip(zip(*selected), (m, n))):
                    continue
                d = Demand(m, n, selected)
                for keep in (False, True):
                    fees = {p: (2+p[0], 1+p[1]) for p in selected}
                    rest = ((int(keep),)*m, (int(keep),)*n)
                    profile = Profile(d, fees, rest)
                    paid = profile.oracle()
                    totals.update(cases=1, peak=_columns(profile, paid), opt=paid)
    for w in range(1, 12):
        for first in (0, 1):
            d = Demand(w+first, 2+first, ([(0, 0)] if first else [])
                       + list(product(range(first, first+w), range(first, first+2))))
            fees = {(i, j): (int(j == d.rows[i][0]), 0) for i, j in d.positions()}
            rest = ((1,)*first+(0,)*w, (0,)*(first+2))
            profile = Profile(d, fees, rest)
            if profile.oracle() != 1 or _columns(profile, 1) != w+first:
                raise ArithmeticError("tight width")
            totals.update(tight=1)
    return totals


def _binary():
    for h in (1, 2):
        d = Demand(3, 4, (p for p in product(range(3), range(4)) if p != (2, h)))
        for bits in combinations(product(d.positions(), (0, 1)), 3):
            fees = {p: [0, 0] for p in d.positions()}
            for cell, side in bits:
                fees[cell][side] = 1
            yield Profile(d, fees, ((0,)*3, (0,)*4)), h


def _sorted():
    rng = Random(171)
    grids = [tuple(i for i in range(6) if mask >> i & 1)
             for mask in range(1, 64) if mask.bit_count() > 1]
    for a, b in product(grids, repeat=2):
        if a[-1] not in b[1:-1]:
            continue
        d = Demand(len(a), len(b), ((i, j) for i in range(len(a))
                                   for j in range(len(b)) if a[i] != b[j]))
        fees = {p: (rng.randrange(33), rng.randrange(33)) for p in d.positions()}
        rest = ((0,)*len(a), (0,)*len(b))
        yield Profile(d, fees, rest), b.index(a[-1])


def _all(cases):
    out = Counter()
    for profile, h in cases:
        out.update(_check(profile, h))
    return out


if __name__ == "__main__":
    print(json.dumps(dict(profiles=_all(_cases()), binary=_all(_binary()), sorted=_all(_sorted()),
                          widths=_width_cases(), missing_neighbor=_cross(),
                          trap={i: trap(i) for i in (2, 8, 128, 32_768)}), indent=2))
