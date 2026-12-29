"""Exclude every improving allocation over the observed cut histograms.

The independent verifier enumerates non-tight counts and uses integer
slack bounds to project the one or two remaining independent counts.
"""

from certificates import dot, require


def slack(game, m, target):
    limits = tuple((target.numerator * m * b - 1) // target.denominator for b in game.b)
    return limits, dot(game.w, limits) - m * game.d


def exclude(game, m, target, *, dense=False):
    limits, allowance = slack(game, m, target)
    if allowance < 0:
        return 0, 0
    tight = []
    loose = []
    for col in game.active.values():
        gap = dot(col, game.w) - game.d
        require(gap >= 0, "published price contradicted")
        if not gap:
            tight.append(col)
        elif gap <= allowance:
            loose.append((gap, col))
    d = len(tight)
    require(d == len(game.axes) and d in (2, 3), "unexpected face")
    base = tight[-1]

    def relative(x):
        return tuple(i - j for i, j in zip(x, base, strict=True))

    # Residual tight columns use the final one as origin. Eliminate y
    # in the first two cap equations using cofactors of its column.
    b = relative(tight[-2])
    a = relative(tight[0]) if d == 3 else (0, 0)
    det = a[0] * b[1] - a[1] * b[0]
    sign = 1 if det > 0 else -1
    det *= sign
    require(d == 2 or det > 0, "singular leading minor")
    c0, c1 = sign * b[1], -sign * b[0]

    def shift(x):
        return c0 * x[0] + c1 * x[1]

    def interval(offset, gap):
        # Each slack lies in [0, floor(gap / weight)].
        s0, s1 = c0 * (gap // game.w[0]), c1 * (gap // game.w[1])
        return (
            -((max(0, s0) + max(0, s1) - offset) // det),
            (offset - min(0, s0) - min(0, s1)) // det,
        )

    origin = tuple(z - m * t for z, t in zip(limits, base, strict=True))
    penalties = [(gap, relative(x), shift(relative(x))) for gap, x in sorted(loose, reverse=True)]
    counts = [0] * len(penalties)
    leaves = possible = 0

    def tail(n, gap, offset):
        nonlocal leaves, possible
        leaves += 1
        lo = hi = 0
        if d == 3:
            low, high = interval(offset, gap)
            lo, hi = max(0, low), min(n, high)
            if lo > hi:
                return
        possible += 1
        room = [
            origin[t] - sum(j * p[1][t] for j, p in zip(counts, penalties, strict=True))
            for t in range(d)
        ]
        for x in range(lo, hi + 1):
            low, high = 0, n - x
            for aa, bb, h in zip(a, b, room, strict=True):
                value = h - aa * x
                if bb > 0:
                    high = min(high, value // bb)
                elif bb < 0:
                    low = max(low, -(value // -bb))
                elif value < 0:
                    high = -1
            require(low > high, ("cheaper dual coordinates", game.key, m, counts, x, low))

    # Congruent shifts of equal price move the projected interval by an integer.
    # A failed integrality check therefore discards all splits of a fixed count.
    combine = (
        not dense
        and d == 3
        and len(penalties) >= 2
        and penalties[-1][0] == penalties[-2][0]
        and (penalties[-1][2] - penalties[-2][2]) % det == 0
    )

    def visit(i, n, gap, offset):
        nonlocal leaves
        if i == len(penalties) or n == 0:
            tail(n, gap, offset)
            return
        penalty, _, change = penalties[i]
        for j in range(min(n, gap // penalty) + 1):
            remaining = gap - j * penalty
            next_offset = offset - j * change
            if combine and i == len(penalties) - 2:
                left, right = interval(next_offset, remaining)
                if left > right:
                    leaves += j + 1
                    continue
                for q in range(j + 1):
                    counts[i], counts[i + 1] = j - q, q
                    tail(n - j, remaining, next_offset + q * (change - penalties[-1][2]))
                counts[i + 1] = 0
            else:
                counts[i] = j
                visit(i + 1, n - j, remaining, next_offset)
        counts[i] = 0

    visit(0, m, allowance, shift(origin))
    return leaves, possible
