"""Separation oracle for weighted products given exact joint degrees.

Each axis maps (class, message) to a fractional purchase cost. The third
input gives cell slack on partial cells, using the original totals.
Class IDs and messages are integers here. Use Fractions for exact LP tests.
"""
from collections import defaultdict
from fractions import Fraction
from itertools import combinations
from random import Random


def best_two(items):
    chosen = []
    for weight, group in items:
        if any(x[1][1] == group[1] and x[0] <= weight for x in chosen):
            continue
        chosen = [x for x in chosen if x[1][1] != group[1]]
        chosen.append((weight, group))
        chosen.sort()
        del chosen[2:]
    return chosen


def classes(axis):
    bins = defaultdict(list)
    for group, weight in axis.items():
        bins[group[0]].append((weight, group))
    return {name: best_two(items) for name, items in bins.items()}


def pair(one, two):
    return one[0] + two[0], one[1], two[1]


def along(left, right, support):
    neighbors = defaultdict(list)
    for (g, h), slack in support.items():
        if slack > 0:
            neighbors[g].append((h, slack))
    for g, entries in left.items():
        if len(entries) < 2:
            continue
        amount, i, k = pair(*entries)
        seen = []
        cheapest = None
        for h, slack in neighbors[g]:
            bucket = right.get(h, ())
            candidates = [pair(x, y) for x in seen for y in bucket
                          if x[1][1] != y[1][1]]
            if slack > 1 and len(bucket) == 2:
                candidates.append(pair(*bucket))
            if cheapest is not None:
                candidates.append(cheapest)
            cheapest = min(candidates, default=None)
            seen = best_two([*seen, *bucket])
        if cheapest is not None:
            cost, j, l = cheapest
            yield cost + amount, (i, k), (j, l)


def separate(rows, cols, support):
    """Return minimum conflict mass and a witness, or None for no conflict."""
    left, right = classes(rows), classes(cols)
    transposed = {(h, g): s for (g, h), s in support.items()}
    forward = list(along(left, right, support))
    backward = [(x, r, c) for x, c, r in along(right, left, transposed)]
    return min([*forward, *backward], default=None)


def round_cover(rows, cols, support, row_price, col_price):
    """Choose an open interval in the rounding sweep, using exact arithmetic."""
    events = defaultdict(int)
    events[0] = events[1] = 0
    cost = 0
    relaxation = 0
    for axis, prices, is_row in [(rows, row_price, True), (cols, col_price, False)]:
        if axis.keys() != prices.keys():
            raise ValueError("price domain")
        for g, x in axis.items():
            p = prices[g]
            if not isinstance(x, (int, Fraction)) or not 0 <= x <= 1:
                raise ValueError("fractional domain")
            if type(p) is not int or p < 0:
                raise ValueError("price")
            relaxation += x * p
            if is_row:
                if x > 0:
                    cost += p
                    if 2 * x < 1:
                        events[2 * x] -= p
            elif 2 * x >= 1:
                cost += p
            elif x > 0:
                events[1 - 2 * x] += p
    witness = separate(rows, cols, support)
    if witness is not None and witness[0] < 1:
        raise ValueError("violated trade", witness)
    winner = None
    start = 0
    for end in sorted(events):
        if start < end:
            item = cost, Fraction(start + end, 2)
            if winner is None or item < winner:
                winner = item
        cost += events[end]
        start = end
    price, threshold = winner
    if price > 2 * relaxation:
        raise AssertionError("threshold bound")
    r = {g for g, x in rows.items() if 2 * x >= threshold}
    c = {g for g, y in cols.items() if 2 * y >= 1 - threshold}
    return price, r, c


def exhaustive(rows, cols, support):
    for i, k in combinations(rows, 2):
        for j, l in combinations(cols, 2):
            if i[1] == k[1] or j[1] == l[1]:
                continue
            if i[0] != k[0] and j[0] != l[0]:
                continue
            s = i[0], j[0]
            t = k[0], l[0]
            if min(support.get(s, 0), support.get(t, 0)) < (2 if s == t else 1):
                continue
            yield rows[i] + rows[k] + cols[j] + cols[l], (i, k), (j, l)


def synthetic_checks():
    # Include slack patterns even when no real table has those slacks.
    rng = Random(113)
    tested = refusals = 0
    for _ in range(700):
        def axis():
            return {(g, rng.randrange(6)): Fraction(rng.randrange(13), 12)
                    for g in range(rng.randrange(1, 6)) for _ in range(rng.randrange(1, 5))}

        rows, cols = axis(), axis()
        support = {(g, h): rng.randrange(3) for g in range(5) for h in range(5)}
        best = separate(rows, cols, support)
        all_edges = list(exhaustive(rows, cols, support))
        if all_edges:
            tested += 1
            if best is None or best[0] != min(x[0] for x in all_edges):
                raise AssertionError((rows, cols, support, best))
            if (best[0], tuple(sorted(best[1], key=list(rows).index)),
                    tuple(sorted(best[2], key=list(cols).index))) not in all_edges:
                raise AssertionError("incorrect witness")
        elif best is not None:
            raise AssertionError("spurious conflict")
        rp = {x: rng.randrange(32) for x in rows}
        cp = {x: rng.randrange(32) for x in cols}
        if best is not None and best[0] < 1:
            try:
                round_cover(rows, cols, support, rp, cp)
            except ValueError:
                refusals += 1
            else:
                raise AssertionError("missed violation")
            for side in (rows, cols):
                for k in side:
                    side[k] = (1 + 2 * side[k]) / 4
        cost, r, c = round_cover(rows, cols, support, rp, cp)
        if cost != sum(rp[x] for x in r) + sum(cp[x] for x in c):
            raise AssertionError("rounding cost")
        if any(not r.intersection(u) and not c.intersection(v)
               for _, u, v in all_edges):
            raise AssertionError("missed rectangle")
    print(f"tested 700 supports, {tested} nonempty, {refusals} infeasible fractions")


if __name__ == "__main__":
    synthetic_checks()
