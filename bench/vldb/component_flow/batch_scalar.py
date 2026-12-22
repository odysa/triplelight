"""One deliberate singleton can pay for a second boundary transfer."""

from fractions import Fraction
from itertools import combinations

from .batch_cap import compositions, shifted
from .batch_cap_discrete import compositions as coefficient
from .batch_padding import prefixes
from .validate import prove

TARGET = Fraction(11, 5)


def replies(h, d):
    """Use both bounded compositions and inclusion-exclusion."""
    histogram = compositions(h - 2, d)
    total = 0
    floor = Fraction(h * 3, h + 2)
    for groups in range(1, h - 1):
        for singles in range(groups + 1):
            ways = coefficient(h - 2, groups, singles, d)
            prove(ways == histogram[groups, singles], "reply counts")
            if not ways:
                continue
            value = shifted(groups + 1, singles, 2)
            floor = min(floor, value)
            total += ways
    prove(floor == TARGET, "mismatched shifted lower bound")
    return floor, total


def geometry(h, d):
    """Crossing a real onset, plus the limiting pre-onset triple."""
    yield "before", (1, d + 1, 1), None
    for start in range(1, h):
        for prefix in prefixes(start, d):
            for length in range(1, h + 1 - start):
                copies, last = divmod(length - 1, d)
                shape = (*prefix, 1, *((d,) * copies), *((last,) if last else ()))
                if len(shape) > 3:
                    prove(shape == (1, 1, d, 1), "unexpected long crossing")
                yield "cross", shape, len(prefix)


def inspect(shape, scalar, h):
    count = 0
    maximum = Fraction(0)
    strict = len(shape) == 4 or scalar is None
    for b in range(len(shape) + 1):
        for charged in combinations(range(len(shape)), b):
            transfer = strict and b >= 3
            left = transfer and 0 in charged
            right = transfer and len(shape) - 1 in charged
            for active in range(max(1, b), sum(shape) + 1):
                charge = 2 * b + 2 * active - (scalar in charged) - left - right
                bill = 2 + active
                prices = [Fraction(charge, bill)]
                if right:
                    prices.append(Fraction(5, 3))
                if left:
                    for size in range(1, h + 1):
                        receive = 2 * min(2, size) + 2 * size + 1
                        prices.append(Fraction(charge + receive, bill + 2 + size))
                count += len(prices)
                maximum = max(maximum, *prices)
    prove(maximum <= TARGET, "interval price or paired price failed")
    return count, maximum


def checks(h, d):
    yield "lower", (h, 2, d), replies(h, d)
    for edge, shape, scalar in geometry(h, d):
        yield edge, (h, 2, d, shape, scalar), inspect(shape, scalar, h)
