"""Whole and clipped offline costs without a key-by-spoke grid."""

from bisect import bisect_left, bisect_right
from math import inf
from fractions import Fraction

from .oracle import RangeMin


def starts(keys, fixed):
    """Smallest valid start for each whole endpoint rank.

    Rank t covers [i,t) ending at or before the successor in a
    fixed posting. For actual whole gaps t is its rank, and i must
    start strictly beyond the previous fixed key. A sentinel N+1
    records the earliest start of a discounted infinite suffix.
    """
    size = len(keys)
    result = [size] * (size + 2)
    for row in fixed:
        low = 0
        for x in row:
            t = bisect_left(keys, x)
            if low < t:
                result[t] = min(result[t], low)
            low = bisect_right(keys, x)
        result[size + 1] = min(result[size + 1], low)
    return result


def forward(keys, owners, lower, count):
    """One forward tree sweep over whole or clipped predecessor windows.

    RangeMin permits a fresh rank wherever all prior updates exclude
    that rank. This sweep inserts to the right of all prior updates.
    """
    size = len(keys)
    tree = RangeMin(size + 1)
    tree.put(0, 0)
    previous = [-1] * count
    finite = 0
    discount = inf
    for i, key in enumerate(keys):
        if lower[size + 1] <= i:
            discount = min(discount, 1 + finite)
        for j in owners[key]:
            tree.interval(previous[j] + 1, i + 1, True)
            previous[j] = i
        finite = 1 + tree.interval(lower[i + 1], i + 1) if lower[i + 1] <= i else inf
        tree.put(i + 1, finite)
    result = min(finite, discount)
    if result == inf:
        raise ValueError("supported primary center")
    return count + result


def both(instance):
    keys = instance.centers()
    owners = {v: [] for v in keys}
    for j, row in enumerate(instance.primary):
        for key in row:
            owners[key].append(j)
    count = len(instance.primary)
    lower = starts(keys, instance.fixed)
    whole = forward(keys, owners, lower, count)
    for i in range(len(keys), 0, -1):
        lower[i] = min(lower[i], lower[i + 1])
    return forward(keys, owners, lower, count), whole


def ratio(n, k):
    if n == 1 or k == 1:
        return Fraction(1)
    return Fraction(2 * n + 2, n + 2)
