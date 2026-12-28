"""A two-size scheduling model. No engine times or observed addresses as inputs."""

from fractions import Fraction


def plan(single, double, lanes):
    """Return the minimum worst lane share and (single,double) counts per busy lane.

    Work is one physical read per coalesced run. Only lengths 1 and 2 are allowed.
    No task is split. All runs must already be independently required and ready.
    A common unknown cost is setup per read plus transfer per page. At least one
    rate is positive. This is a deterministic calculation, not an I/O model fit.
    """
    if any(type(x) is not int for x in (single, double, lanes)):
        raise ValueError("integer counts")
    if min(single, double) < 0 or lanes < 1:
        raise ValueError("domain")
    runs = single + double
    if not runs:
        return Fraction(0), []
    k = min(lanes, runs)
    pages = runs + double
    low, n = divmod(runs, k)
    high = low + int(n != 0)

    def capacity(limit):
        return (k - n) * min(2 * low, limit) + n * min(2 * (low + 1), limit)

    lo, hi = high, 2 * high
    while lo < hi:
        mid = (lo + hi) // 2
        if capacity(mid) < pages:
            lo = mid + 1
        else:
            hi = mid
    # Fill shorter lanes first, then longer ones. No graph-specific order.
    remaining = double
    allocation = []
    for i in range(k):
        tasks = low + int(i >= k - n)
        two = min(remaining, tasks, lo - tasks)
        allocation.append((tasks - two, two))
        remaining -= two
    if remaining:
        raise ArithmeticError("incomplete placement")
    return max(Fraction(high, runs), Fraction(lo, pages)), allocation


def schedule(lengths, lanes):
    """Assign the input positions. A reader must preserve logical drain order."""
    lengths = tuple(lengths)
    if any(type(x) is not int or x not in (1, 2) for x in lengths):
        raise ValueError("unsupported length")
    singles = [i for i, x in enumerate(lengths) if x == 1]
    doubles = [i for i, x in enumerate(lengths) if x == 2]
    score, bins = plan(len(singles), len(doubles), lanes)
    counts = [list(row) for row in bins]
    where = [0, 0]
    groups = [[] for _ in bins]
    for i, x in enumerate(lengths):
        j = x - 1
        while not counts[where[j]][j]:
            where[j] += 1
        groups[where[j]].append(i)
        counts[where[j]][j] -= 1
    return score, groups
