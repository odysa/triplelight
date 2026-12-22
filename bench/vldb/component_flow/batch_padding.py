"""A one-time scalar prefix after the observed heap allowance reaches d."""

from fractions import Fraction
from functools import cache

from .batch_cap import HEAD, pieces
from .batch_cap_discrete import counts
from .batch_edge import bounds
from .validate import prove


def readiness_price(h, k):
    return min(Fraction(2), Fraction(h * (k + 1), k + h))


def deliberate(h, k, d):
    if min(k, d) < 2:
        return None
    chi = pieces(h, d)
    u = h - 1 - (chi - 2) * d
    if chi < 3 or u < 3:
        return None
    a = u - 1
    m = chi + a - 1
    price = Fraction(m * (k + 2) - a, k + m)
    upper = min(Fraction(h * (k + 1), k + h), k + 1 - Fraction(1, d - 1), Fraction(chi * (k + 2), k + chi))
    if not max(k, 2 + Fraction(1, k + 2)) <= price <= upper:
        return None
    early = pieces(h, d + 1)
    if early == chi:
        residual = h - 1 - (chi - 2) * (d + 1)
        if residual > 2 or Fraction(chi * (k + 2) - (3 - residual), k + chi) > price:
            return None
        early -= 1
    if Fraction(early * (k + 2), k + early) > price:
        return None
    return a, m, price


def policy(profile, d, a):
    """Commit by current capacity and ready occupants only."""
    online = profile.augment(d)
    i, remaining = 0, None
    cuts = []
    while i < online.n:
        if remaining is None and (online.budget - online.ready[i] * online.entry) // HEAD == d:
            remaining = a
        if remaining:
            i += 1
            remaining -= 1
        else:
            i = online.last(i)
        cuts.append(i)
    return tuple(cuts)


def width(h, k, d):
    low, _, high, _, _ = bounds(h, k, d)
    current = max(low, readiness_price(h, k)) if h >= 3 and k >= 2 else low
    prove(current <= high, "color bound inconsistent")
    case = deliberate(h, k, d)
    if case is None:
        return low, high, current, high, 0

    a, m, price = case
    histogram = counts(h, k, d, 2)
    prove(histogram[price] > 0 and min(histogram) == price, "missing tight composition")
    prove(current <= price <= high, "padding contradicts older prices")
    return low, high, price, price, sum(histogram.values())


def prefixes(length, d):
    """First group is unrestricted. Every later group has at least d+1 slots."""
    yield (length,)
    for last in range(d + 1, length):
        for head in prefixes(length - last, d):
            yield (*head, last)


@cache
def exposure(k, groups, singles):
    """All numbers of charged groups and numbers of unavoidable single-owner charges."""
    ceiling = Fraction(2)
    size = 0
    for billed in range(groups + 1):
        least = max(0, billed - groups + singles)
        for one in range(least, min(billed, singles) + 1):
            size += 1
            ceiling = max(ceiling, Fraction(billed * (k + 2) - one, k + billed))
    return ceiling, size


def crossings(h, k, d, a, m, price):
    for prefix in range(1, h):
        for first in prefixes(prefix, d):
            for length in range(1, h - prefix + 1):
                scalar = min(a, length)
                copies, final = divmod(length - scalar, d)
                rest = (1,) * scalar + (d,) * copies + ((final,) if final else ())
                groups = len(first) + len(rest)
                prove(groups <= m + 1, "too many crossing groups")
                singles = scalar
                if groups > m:
                    prove(first == (1,) and prefix + length == h and final == 1, "unexpected crossing shape")
                    singles += 2
                maximum, size = exposure(k, groups, singles)
                prove(maximum <= price, "active support subset exceeds bound")
                yield "crossing", (h, k, d, first, length), (rest, singles, maximum, size)
