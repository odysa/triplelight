"""Detect an unavoidable low-end penalty from the live bits of a median search."""

from functools import lru_cache

from .role_costs import require


def shape(n, m):
    """For widths through 16 the old Clipped tree can overrun only on these spans."""
    require(3 <= m <= n <= 16, "outside small spans")
    return (
        11 <= n <= 12
        and 9 <= m <= 10
        or 13 <= n <= 14
        and 11 <= m <= 12
        or 15 <= n <= 16
        and (9 <= m <= 10 or 13 <= m <= 14)
    )


def forced(n, m, mask):
    """A set bit names a still unseen rank in the current suffix, low relative rank zero."""
    if not shape(n, m):
        return False
    k = m // 2
    if not mask & (1 << k):
        return False
    lower = mask & ((1 << k) - 2)
    upper = mask & ((1 << (m - 1)) - (2 << k))
    if n >= 15 and m <= 10:
        once, twice, near = upper, lower, 3 << (k - 2)
    else:
        once, twice, near = lower, upper, (1 if n <= 14 else 3) << (k + 1)
    return bool(once and twice & (twice - 1) and twice & near)


def full_leaf(mask, left, right, k, pivots):
    """Check the two increasing assignments separately, without simulating the combined search."""
    require(pivots[-1] == k, "leaf identity")
    below = [i for i in pivots[:-1] if i < k]
    above = [-i for i in pivots[:-1] if i > k]
    require(len(below) + len(above) + 1 == len(pivots), "repeated leaf")
    require(max([left - 1, *below]) == k - 1 and max([-right, *above]) == -k - 1, "not a singleton leaf")

    def covers(points, marks, lo, goal):
        prior = lo
        for i, test in enumerate(points):
            mark = next((q for q in marks if q > prior), None)
            bound = points[i + 1] if i + 1 < len(points) else goal
            if mark is None or mark >= bound:
                return False
            prior = test
        return True

    lower = (q for q in range(left, k) if mask >> q & 1)
    higher = (-q for q in range(right - 1, k, -1) if mask >> q & 1)
    return bool(mask >> k & 1) and covers(below, lower, left - 1, k) and covers(above, higher, -right, -k)


def low_is_feasible(mask, deadlines):
    """Allow any physical pivot in the current interval, including an inactive one."""
    width = len(deadlines) // 2
    require(len(deadlines) == 2 * width + 1 and mask & 1, "ordered deadlines")

    @lru_cache(maxsize=None)
    def possible(lo, hi, spent):
        if not mask & ((1 << hi) - (1 << lo)):
            return True
        if min(deadlines[2 * lo : 2 * hi + 1]) <= spent:
            return False
        return any(possible(lo, i, spent + 1) and possible(i + 1, hi, spent + 1) for i in range(lo, hi))

    return min(deadlines) > 0 and possible(1, width, 1)
