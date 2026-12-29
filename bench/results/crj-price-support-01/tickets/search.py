"""Optional searches for reproducible finite-table witnesses. See PROOF.md."""

import argparse
import sys
from fractions import Fraction as F
from itertools import combinations_with_replacement, permutations
from math import lcm
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from certificates import GAME, dot, games, require, rows


def best_pair(g, m, axes):
    # Common scale converts normalized line intersections into integer arithmetic.
    den = lcm(*(g.known[k] for k in axes))
    norm = {i: tuple(g.costs[k][i] * (den // g.known[k]) for k in axes) for i in g.visible}
    winner = None
    for a, b in combinations_with_replacement(norm, 2):
        lines = [(x * m, y - x) for x, y in zip(norm[a], norm[b], strict=True)]
        trials = {0, m}
        for i, (offset, slope) in enumerate(lines):
            for v, w in lines[:i]:
                if w != slope:
                    n = (offset - v) // (w - slope)
                    if 0 <= n < m:
                        trials.update((n, n + 1))
        for n in trials:
            score = max(x + y * n for x, y in lines)
            candidate = (score, tuple((i, t) for i, t in [(a, m - n), (b, n)] if t))
            if winner is None or candidate < winner:
                winner = candidate
    return F(winner[0], den * m), dict(winner[1])


def certify(g, counts):
    """Retain the direct-cap witness separately from the certified envelope."""
    m = sum(counts.values())
    high, divisor = 0, 1
    for k, cost in g.costs.items():
        total = sum(n * cost[j] for j, n in counts.items())
        bound = g.lower[k - 1]
        if total * divisor > high * bound:
            high, divisor = total, bound
    exact = [
        k
        for k, b in g.known.items()
        if sum(n * g.costs[k][j] for j, n in counts.items()) * divisor == high * b
    ]
    return F(high, divisor * m), min(exact, default=0)


def pairs(path):
    data = games(path)
    tables = rows("budget.tsv")
    print(
        "batch\tmodel\tM\tvisible_pair_lb\tpair_upper\tdirect_cap\tcuts_zero_based\tbeats_restricted\timprovement"
    )
    for i, g in enumerate(data):
        for j in range(9):
            row = tables[9 * i + j]
            require((row["batch"], row["model"]) == g.key, "table key")
            m = int(row["M"])
            lower, choices = best_pair(g, m, g.axes)
            upper, exact = certify(g, choices)
            require(lower <= upper, "pair bracket")
            ratio = F(row["witness_upper"])
            print(
                *g.key,
                m,
                lower,
                upper,
                exact,
                ",".join(f"{u}*{n}" for u, n in choices.items()),
                int(upper < ratio),
                ratio - upper,
                sep="\t",
            )


class Limit(Exception):
    pass


def room3(columns, m, room, xlimit=None, ylimit=None):
    # Projection of x,y,z counts with x+y+z=m, A x+B y<=C. Eliminate y.
    lo, hi = 0, m
    below = [(0, -1, 0)]
    above = [(1, 1, m)]
    if xlimit is not None:
        hi = min(hi, xlimit)
        above.append((0, 1, ylimit))
    for (a, b, c), r in zip(zip(*columns, strict=True), room, strict=True):
        x, y, v = a - c, b - c, r - m * c
        if y == 0:
            if x > 0:
                hi = min(hi, v // x)
            elif x < 0:
                lo = max(lo, -(v // -x))
            elif v < 0:
                return
        else:
            (above if y > 0 else below).append((x, y, v))
    for a, b, c in above:
        for d, e, f in below:
            u, z = b * d - e * a, b * f - e * c
            if u > 0:
                hi = min(hi, z // u)
            elif u < 0:
                lo = max(lo, -(z // -u))
            elif z < 0:
                return
            if lo > hi:
                return
    for x in range(lo, hi + 1):
        y0 = max(-((c - a * x) // -b) for a, b, c in below)
        y1 = min((c - a * x) // b for a, b, c in above)
        if y0 <= y1:
            yield x, y0, y1


def room2(columns, m, room):
    lo, hi = 0, m
    for (a, b), r in zip(zip(*columns, strict=True), room, strict=True):
        u, z = a - b, r - b * m
        if u > 0:
            hi = min(hi, z // u)
        elif u < 0:
            lo = max(lo, -(z // -u))
        elif z < 0:
            return
    if lo <= hi:
        yield 0, lo, hi


def family(vectors, support, extras):
    """Find equal substitutions among the cheapest positive-premium columns."""
    if len(support) != 3 or len(extras) < 3:
        return None
    (gap, i), (other, j), (_, last) = sorted(extras)[:3]
    if gap != other:
        return None

    def diff(child, parent):
        return tuple(x - y for x, y in zip(vectors[child], vectors[parent], strict=True))

    for parents in permutations(support):
        a, b, c = parents
        u, v, _ = diff(a, c)
        x, y, _ = diff(b, c)
        if u * y <= v * x:
            continue
        for left, right in ((i, j), (j, i)):
            delta = diff(left, a)
            if delta == diff(right, b):
                return parents, (left, right, last), delta, diff(last, c)
    return None


def grouped(vectors, pattern, room, remaining, budget):
    """Bound the parent totals before assigning the three substitutions."""
    parents, children, delta, eta = pattern
    a, b, c = (vectors[i] for i in parents)
    u, v = room[0] - remaining * c[0], room[1] - remaining * c[1]

    def displacements(w):
        return w[0] - c[0], w[1] - c[1]

    au, av = displacements(a)
    bu, bv = displacements(b)
    det = au * bv - av * bu
    require(det > 0, "orientation")

    def possible(j, k):
        base = j * u + k * v
        change = [0, -j * delta[0] - k * delta[1], -j * eta[0] - k * eta[1]]
        low = base + remaining * min(change) - max(j, 0) * budget[0] - max(k, 0) * budget[1]
        high = base + remaining * max(change) - min(j, 0) * budget[0] - min(k, 0) * budget[1]
        return range(max(0, -(-low // det)), min(remaining, high // det) + 1)

    for x in possible(bv, -bu):
        for y in possible(-av, au):
            z = remaining - x - y
            if z < 0:
                continue
            residual = [r - i * x - j * y - k * z for r, i, j, k in zip(room, a, b, c, strict=True)]
            for t, lo, hi in room3([delta, eta, (0, 0, 0)], remaining, residual, x + y, z):
                left = min(x, t)
                right = t - left
                for s in range(lo, hi + 1):
                    yield {
                        i: n
                        for i, n in zip(
                            parents + children,
                            [x - left, y - right, z - s, left, right, s],
                            strict=True,
                        )
                        if n
                    }


def search(g, m, first, cap, group=True):
    vectors = g.active
    cols = [vectors[j] for j in g.support]
    extras = sorted(
        ((dot(g.w, v) - g.d, j) for j, v in vectors.items() if j not in g.support), reverse=True
    )
    require(all(cost > 0 for cost, j in extras), "untreated tie")
    pattern = family(vectors, g.support, extras) if group else None
    if pattern:
        children = pattern[1]
        extras = [(gap, j) for gap, j in extras if j not in children]
    selected = {}
    visits = 0

    def score(counts):
        return max(
            F(sum(n * vectors[j][i] for j, n in counts.items()), m * b) for i, b in enumerate(g.b)
        )

    best = dict(first)
    threshold = score(best)

    def refresh():
        return [(threshold.numerator * m * b - 1) // threshold.denominator for b in g.b]

    limit = refresh()
    initial_slack = dot(g.w, limit) - m * g.d
    slack = initial_slack

    def dfs(depth, remaining, base, reduced):
        nonlocal best, threshold, limit, visits, slack
        if reduced > slack:
            return
        visits += 1
        if visits > cap:
            raise Limit
        if depth < len(extras) and remaining:
            cost, j = extras[depth]
            v = vectors[j]
            for n in range(min(remaining, (slack - reduced) // cost) + 1):
                if reduced + n * cost > slack:
                    break
                if n:
                    selected[j] = n
                dfs(
                    depth + 1,
                    remaining - n,
                    tuple(x + n * y for x, y in zip(base, v, strict=True)),
                    reduced + n * cost,
                )
            selected.pop(j, None)
            return
        room = [x - y for x, y in zip(limit, base, strict=True)]

        def tails():
            if pattern:
                budget = [(slack - reduced) // w for w in g.w]
                yield from grouped(vectors, pattern, room, remaining, budget)
                return
            for x, lo, hi in (room2 if len(cols) == 2 else room3)(cols, remaining, room):
                for y in range(lo, hi + 1):
                    counts = (x, y, remaining - x - y) if len(cols) == 3 else (y, remaining - y)
                    yield {j: n for j, n in zip(g.support, counts, strict=True) if n}

        for leaf in tails():
            candidate = selected | leaf
            val = score(candidate)
            if val < threshold:
                best, threshold = candidate, val
                limit = refresh()
                slack = dot(g.w, limit) - m * g.d

    complete = True
    if len(cols) > 1:
        try:
            dfs(0, m, (0,) * len(cols), 0)
        except Limit:
            complete = False
    upper, cap_k = certify(g, best)
    require(sum(best.values()) == m and threshold <= upper, "allocation or bracket")
    return complete and upper == threshold, upper, best, cap_k, visits, initial_slack, slack


def pool(path, limit, group):
    tables, pairs = rows("budget.tsv"), rows("pairs.tsv")
    print(
        "batch\tmodel\tM\tclosed_visible\tupper\tcap\tcuts_zero_based\tbeats_restricted\tbeats_both\tvisits\tinitial_slack\tfinal_slack"
    )
    for i, g in enumerate(games(path)):
        for j in range(9):
            a, b = tables[9 * i + j], pairs[9 * i + j]
            x, y = F(a["witness_upper"]), F(b["pair_upper"])
            if x < y:
                first = {
                    k: n
                    for k, n in zip(g.support, map(int, a["allocation"].split(",")), strict=True)
                    if n
                }
            else:
                first = dict(tuple(map(int, p.split("*"))) for p in b["cuts_zero_based"].split(","))
            closed, upper, best, k, visits, s0, s = search(g, 2**j, first, limit, group)
            print(
                *g.key,
                2**j,
                int(closed),
                upper,
                k,
                ",".join(f"{u}*{n}" for u, n in sorted(best.items())),
                int(upper < x),
                int(upper < min(x, y)),
                visits,
                s0,
                s,
                sep="\t",
                flush=True,
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pool", choices=["pairs", "initial", "visible"])
    parser.add_argument("--game", type=Path, default=GAME)
    args = parser.parse_args()
    if args.pool == "pairs":
        pairs(args.game)
    elif args.pool == "initial":
        pool(args.game, 12000, False)
    else:
        pool(args.game, 85000, True)
