"""Independent lattice-index checks for low-dimensional, positively priced faces."""

from fractions import Fraction
from itertools import combinations
from math import gcd, lcm

from cuts import dot, require, sub


def determinant(a):
    if len(a) == 1:
        return a[0][0]
    if len(a) == 2:
        return a[0][0] * a[1][1] - a[0][1] * a[1][0]
    (x, y, z), (u, v, w), (p, q, r) = a
    return x * (v * r - w * q) - y * (u * r - w * p) + z * (u * q - v * p)


def divisor(rows):
    """Rank and gcd of maximal minors after dropping a price-determined last coordinate."""
    rows = [r[:-1] for r in set(rows) if any(r)]
    if rows:
        dimension = len(rows[0])
        require(1 <= dimension <= 3, "bounded price dimension")
        for k in range(min(dimension, len(rows)), 0, -1):
            g = 0
            for idx in combinations(range(dimension), k):
                projected = [tuple(r[i] for i in idx) for r in rows]
                for square in combinations(projected, k):
                    g = gcd(g, determinant(square))
            if g:
                return k, g
    return 0, 1


def periods(chain, origin, steps, points, weights, counts):
    deltas = sorted({sub(row, origin) for row in points})
    rank, index = divisor(deltas)
    require(all(dot(d, weights) == 0 for d in deltas), "nonorthogonal direct differences")
    require(divisor(steps) == (rank, index), "lattice index")
    require(chain.basis(deltas) == chain.basis(steps), "integer basis")
    lattice = chain.Affine(origin, steps)
    require(lattice.period(origin) == 1, "origin period")
    outside = tuple(n + 1 for n in origin)
    require(lattice.period(outside) is None, "outside priced hyperplane")
    counts["rank_" + str(rank)] += 1
    counts["nonprimitive_projected_index"] += int(index > 1)
    for delta in deltas:
        if not any(delta):
            continue
        # Each target is a convex combination of two actual optimum vectors.
        for draws in (2, 3, 5):
            target = tuple(x + Fraction(y, draws) for x, y in zip(origin, delta, strict=True))
            scale = lcm(*(z.denominator for z in target))
            extra = tuple(int(scale * z) for z in sub(target, origin))
            newrank, newindex = divisor(deltas + [extra])
            require(rank == newrank and index % newindex == 0, "unexpected denominator")
            period = scale * (index // newindex)
            require(lattice.period(target) == period and draws % period == 0, "period versus full cuts")
            counts.update(targets=1, period_above_coordinate_denominator=int(period > scale))
    return rank
