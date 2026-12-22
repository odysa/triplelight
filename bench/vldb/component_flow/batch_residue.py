"""A randomized causal rule for a discontinuous width profile."""

from fractions import Fraction
from math import isqrt


def cuts(profile, residue, *, clip=False):
    """Use the next endpoint of a chosen color, or dispatch one owner."""
    h = profile.width
    if type(residue) is not int or not 0 <= residue < h:
        raise ValueError("unknown endpoint color")
    start = 0
    while start < profile.n:
        end = start + 1 + (residue - start - 1) % h
        last = profile.last(start)
        if end > last:
            end = last if clip else start + 1
        yield end
        start = end


def extra(h, m):
    """Mean number of additional fixed turns at a comparator gap."""
    return Fraction((m - 1) * (2 * h - m), 2 * h)


def price(h, p, m):
    return 1 + p * extra(h, m) / (p + m)


def optimum(h, p):
    """Use an exact derivative floor even for a nonintegral fixed price."""
    p = Fraction(p)
    if p < 0 or h < 1:
        raise ValueError("invalid price or width")
    if not p:
        return Fraction(1), tuple(range(1, h + 1))
    u, v = p.as_integer_ratio()
    floor = (isqrt((u + v) * (u + 2 * h * v)) - u) // v
    candidates = sorted({min(h, max(1, i)) for i in (floor, floor + 1)})
    top = max(price(h, p, m) for m in candidates)
    return top, tuple(m for m in candidates if price(h, p, m) == top)
