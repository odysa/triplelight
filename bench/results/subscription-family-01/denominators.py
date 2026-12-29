"""Exact arithmetic checks for the common-denominator statements in PRICES.md."""

import sys
from itertools import combinations, product
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from model import VERTICES, Trace, best


def determinant(rows):
    if not rows:
        return 1
    return sum(
        (-1) ** j * x * determinant(tuple(r[:j] + r[j + 1 :] for r in rows[1:]))
        for j, x in enumerate(rows[0])
        if x
    )


def geometry(m):
    # Prefix variables P_1 through P_m, with P_0 fixed. Taking b=e
    # includes ordinary incidence rows, including the cube boundaries.
    normals = {
        tuple(2 * (i == e) - (i == a) - (i == b) for i in range(1, m + 1))
        for e in range(1, m + 1)
        for a in range(e)
        for b in range(a, e + 1)
    }
    values = {abs(determinant(rows)) for rows in combinations(normals, m)}
    assert max(values) == 1 << m
    if m == 2:
        vertices(normals)
    else:
        assert values == {0, 1, 2, 3, 4, 6, 8}
    print(
        "Dimension", m, "normals", len(normals), "absolute determinants", sorted(values)
    )


def vertices(normals):
    # Convert prefix normals to price normals and intersect all lines in the square.
    lines = {(a + b, b, c) for a, b in normals for c in range(a + 2 * b + 1)}
    square = set()
    for (a, b, c), (e, f, g) in combinations(lines, 2):
        det = a * f - b * e
        if not det:
            continue
        x, y = c * f - b * g, a * g - c * e
        if det < 0:
            x, y, det = -x, -y, -det
        if 0 <= x <= det and 0 <= y <= det:
            assert 4 * x % det == 4 * y % det == 0
            square.add((4 * x // det, 4 * y // det))
    assert len(square) == 11
    assert {(x % 4, y % 4) for x, y in square} == set(VERTICES) | {(0, 0)}
    assert {(x % 4, y % 4) for x, y in square if x + y <= 4} == set(VERTICES[:-1]) | {
        (0, 0)
    }


def validate(groups, k, scale):
    m = len(groups[0][0])
    for w, n, p in groups:
        assert n > 0 and 0 < p <= scale and len(w) == m
        # A weight pattern is the sum of one or two interval indicators
        # with a common right end. Reconstruct and check this condition.
        end = max(i for i, x in enumerate(w) if x)
        starts = [
            next(i for i, x in enumerate(w) if x >= t) for t in range(1, max(w) + 1)
        ]
        assert 1 <= len(starts) <= 2
        assert w == tuple(sum(a <= i <= end for a in starts) for i in range(m))
    for i in range(m):
        assert sum(n * p * w[i] for w, n, p in groups) == scale * k


def proper_hulls(groups, k, scale, omitted, plans):
    # Give successive bookings of a type to consecutive labels cyclically.
    # Each of its n individual groups must occur in exactly p of the plans.
    m = len(groups[0][0])
    assert len(plans) == scale
    for counts in plans:
        for i in range(m):
            if i != omitted:
                assert (
                    sum(c * w[i] for c, (w, _, _) in zip(counts, groups, strict=True))
                    == k
                )
    for j, (_, n, p) in enumerate(groups):
        sizes = [plan[j] for plan in plans]
        assert all(0 <= s <= n for s in sizes) and sum(sizes) == n * p
        # The cyclic construction follows from these counts alone.


def score(groups, k, scale, prices, d):
    """Scaled maximum violation for empty/full marginals at fixed prices."""
    whole, rem = divmod(k * sum(prices), d)
    states = {rem: -scale * whole}
    for w, n, p in groups:
        total = sum(x * y for x, y in zip(prices, w, strict=True))
        lo, r = divmod(total, d)
        # Each full coefficient can be either floor or ceil. Its tight
        # offset is zero or (d-r)/d. All other supported mass is empty.
        after = {}
        for up in range(n + 1 if r else 1):
            income = p * (n * lo + up)
            for old, s in states.items():
                carry, new = divmod(old + up * (d - r), d)
                value = s + income - scale * carry
                if new not in after or value > after[new]:
                    after[new] = value
        states = after
    return max(0, max(states.values()))


def grid(groups, k, scale, bound):
    m = len(groups[0][0])
    values = [
        max(score(groups, k, scale, a, d) for a in product(range(d), repeat=m))
        for d in range(1, bound + 1)
    ]
    print("K", k, "dimension", m, "scaled by", scale, "maxima at d=1..", bound, values)
    return values


def family(m, minimum=None):
    d = 1 << m
    r = d - 1
    k = r << (m - 1)
    groups = [
        (tuple(1 if i < j else 2 if i == j else 0 for i in range(m)), r << j, 1)
        for j in range(m)
    ]
    extra = max(0, (minimum or k) - k)
    if extra:
        groups.append(((1,) * m, extra, 2))
        k += extra
    validate(groups, k, 2)
    for h in range(m):
        plans = []
        for sign in (1, -1):
            diff = [-(1 << i) if i < h else 1 << h if i == h else 0 for i in range(m)]
            plan = [(groups[i][1] + sign * diff[i]) // 2 for i in range(m)]
            plans.append(plan + ([extra] if extra else []))
        proper_hulls(groups, k, 2, h, plans)

    target = tuple(1 << (m - i - 1) for i in range(m))
    assert all(
        sum(x * y for x, y in zip(w, target, strict=True)) == d
        for w, _, _ in groups[:m]
    )
    if m <= 4:
        assert score(groups, k, 2, target, d) == 1
    if m <= 3:
        assert grid(groups, k, 2, d) == [0] * (d - 1) + [1]
    # Sharp repetition threshold in the odd-multiplicity construction.
    if m <= 4 and not extra:
        fewer = [(w, (r - 2) << j, 1) for j, (w, _, _) in enumerate(groups)]
        reduced = (r - 2) << (m - 1)
        validate(fewer, reduced, 2)
        prices = (target[0] - 1,) + target[1:]
        assert score(fewer, reduced, 2, prices, d - 1) == 1
    return k


def thirds():
    # The eighth grid alone misses this three-gap point.
    groups = [
        ((1, 2, 0), 16, 1),
        ((0, 1, 2), 16, 2),
        ((1, 1, 1), 16, 2),
        ((1, 0, 0), 16, 3),
    ]
    validate(groups, 32, 3)
    for h, values in enumerate(((5, 5, 6), (4, 6, 6), (5, 5, 6))):
        plans = []
        for x in values:
            if h == 0:
                y, z = 2 * x, 32 - 4 * x
            elif h == 1:
                y, z = (16 + x) // 2, 16 - x
            else:
                y = z = 16 - x
            plans.append((x, y, z, 16))
        proper_hulls(groups, 32, 3, h, plans)
    assert score(groups, 32, 3, (1, 1, 1), 3) == 2
    assert grid(groups, 32, 3, 8) == [0, 0, 2, 0, 0, 2, 0, 0]


def physical(extra):
    pad = ["F" + str(i) for i in range(extra)]
    outside = [65 * min(7, extra - i) for i in range(0, extra, 7)]
    trace = Trace(
        pad + list("DEGRRYRPUVXPYYXUV") + pad,
        outside + [260, 129, 325, 130, 261] + outside,
    )
    u = len(outside) + 2
    k = 3 + extra
    fixed = {
        e
        for e in trace.stays
        if trace.requests[e][0] in pad and trace.requests[e][1] == 1
    }
    assert len(fixed) == extra

    def pair(name):
        found = {
            e
            for e, (a, b) in trace.stays.items()
            if a >= u and trace.requests[e][0] == name
        }
        assert len(found) == 2
        return found

    def word(name, bit):
        return next(e for e in pair(name) if trace.requests[e][1] == bit)

    p, x, y = map(pair, "PXY")
    xa, yb, ua, va = word("X", 1), word("Y", 2), word("U", 1), word("V", 1)
    mix = [fixed | s for s in (p | {xa}, p | {yb}, x | y | {ua}, x | y | {va})]
    alt = [fixed | s for s in (p | x | {yb}, p | y | {xa}, x | {ua}, y | {va})]
    assert trace.marginals(mix) == trace.marginals(alt)
    for plans, exception in ((mix, u + 1), (alt, u)):
        for t, counts in enumerate(zip(*map(trace.loads, plans), strict=True)):
            assert sum(counts) <= 4 * k and (t == exception or max(counts) <= k)
    groups = trace.projected(mix, u, u + 1)
    scores = [
        max(best(groups, k, 4, a, b, d) for a, b in product(range(d), repeat=2))
        for d in range(1, 5)
    ]
    assert scores == [0, 0, 0, 2]
    print("Contiguous K", k, "two gaps scaled by four, d=1..4", scores)


def ties(m):
    names = [str(i) for i in range(m)]
    events = names + names[:1] + [c for c in names[1:] for _ in range(2)]
    trace = Trace(events, [65] * m + [129] + [130] * (m - 2) + [66])
    gaps = range(m - 1, 2 * m - 1)
    for j, c in enumerate(names):
        (g,) = [v for v in trace.visits if v.column == c and len(v.incoming) == 2]
        w = tuple(sum(trace.spans(e, t) for e, _ in g.incoming) for t in gaps)
        assert w == tuple(1 if i < j else 2 if i == j else 0 for i in range(m))
        assert sum(z << (m - i - 1) for i, z in enumerate(w)) == 1 << m


if __name__ == "__main__":
    if not __debug__ or len(sys.argv) != 1:
        raise SystemExit("use python3 -IBS -Werror denominators.py")
    geometry(2)
    geometry(3)
    for m in range(2, 9):
        family(m)
    assert family(3, 64) == 64
    thirds()
    for extra in (0, 1, 61):
        physical(extra)
    for m in range(3, 17):
        ties(m)
    print("Physical ties checked at m=3..16. Geometry only.")
