"""Sharp OPTIONAL intervals with bounds on the number of distinct predicate parents."""
from .model import counts
from factor_scope import require


def packed_square(m, limit, minimum):
    """Maximize squared column loads of m edges at capacity limit."""
    if limit == 1:
        return m
    width = max(minimum, (m + limit - 1) // limit)
    full, extra = divmod(m - width, limit - 1)
    return full * limit**2 + width - full + extra * (extra + 2)


def bound(cells, sizes, parents, minimum, inverse=False):
    """The first continuation has a parent interval, the second a parent floor."""
    counts(cells)
    counts(sizes)
    counts(parents)
    counts([minimum])
    a, b = cells
    m, n = sizes
    lo, hi = parents
    require(int(m > 0) <= lo <= hi <= m and int(n > 0) <= minimum <= n)
    require(not inverse or m == n)
    tail = max(1, n)
    if not m:
        return (a + b) * tail, (a + b) * tail
    low = a * m + b * (min(m, tail) if hi == 1 else 1)
    if inverse:
        return low, a * packed_square(m, hi, minimum) + b * m
    surplus = n - minimum

    def high(h):
        return a * (m + h * surplus) + b * max(tail, m - h + 1 + surplus)

    return low, max(high(lo), high(hi))
