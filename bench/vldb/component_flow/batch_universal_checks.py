"""Independent response pricing and boundary cases of the onset policy."""

from fractions import Fraction
from functools import cache

from .batch_cap import pieces
from .batch_cap_discrete import counts
from .batch_universal import select
from .validate import prove


@cache
def replies(size, d):
    """For b parts, assign all excess to as few nonsingleton parts as possible."""
    values = []
    for b in range((size + d - 1) // d, size + 1):
        wide = (size - b + d - 2) // (d - 1)
        values.append((b, b - wide))
    return values


def weakest(h, k, d, first):
    num = (k + 2) * (h + 1)
    den = 1
    for b, singles in replies(h - first, d):
        current = (b + 1) * (k + 2) - singles - (first == 1)
        if current * den < num * (k + b + 1):
            num, den = current, k + b + 1
    price = Fraction(num, den)
    if h <= 16:
        prove(price == min(counts(h, k, d, first)), "composition response")
    return price


def lower(h, k, d):
    chi = 1 + (h - 2 + d) // d
    basic = Fraction(chi * (k + 1), k + chi)
    if k == 1 or d == 1:
        return basic, ()
    arms = tuple(weakest(h, k, d, j) for j in range(1, min(3, h)))
    solo = Fraction(h * (k + 1), k + h)
    result = max(basic, min(solo, max(arms)))
    if h >= 3:
        result = max(result, min(2, solo))
    if h == d + 2 and k in (2, 3) and (d >= 3 or k == 3):
        result = max(result, Fraction(5 * (k + 2) - 1, 2 * k + 5))
    return Fraction(result), arms


def audit(h, k, d):
    decision = select(h, k, d)
    value, replies = lower(h, k, d)
    prove(value == decision.price, f"bounds disagree at {(h, k, d)}")
    return decision, replies


def before(h, k, d, threshold):
    """At most one prior comparison can reach all chi groups."""
    chi = pieces(h, d)
    spare = h - 2 - (chi - 2) * (threshold + 1)
    prove(spare <= 1, "too many seats before onset")
    maximum = Fraction((chi - 1) * (k + 2), k + chi - 1)
    if spare >= 0:
        maximum = max(maximum, Fraction(chi * (k + 2) - 2 + spare, k + chi))
    return maximum


def crossing(h, k, d, threshold, a, price):
    chi = pieces(h, d)
    m = chi + a - 1
    total = critical = 0
    maximum = Fraction(2)
    for p in range(1, 2 + (h - 2) // (threshold + 1)):
        prefix = 1 + (p - 1) * (threshold + 1)
        for length in range(1, h + 1 - prefix):
            count = min(a, length)
            groups = p + count + (length - count + d - 1) // d
            charge = groups * (k + 2) - count
            if groups > m:
                prove(groups == m + 1 and p == 1 and length == h - 1, "wrong crossing shape")
                prove((length - count) % d == 1, "last boundary is wide")
                charge -= 2
                critical += 1
            else:
                prove(groups - count <= m - a, "not enough scalars")
            prove(charge * price.denominator <= (k + groups) * price.numerator, "crossing")
            if charge * maximum.denominator > (k + groups) * maximum.numerator:
                maximum = Fraction(charge, k + groups)
            total += 1
    prove(critical == 1, "missing crossing")
    return total, maximum


def bands(h, k, d, chosen):
    if chosen.rules != ("onset",) or chosen.scalars < 2:
        return
    low, high = chosen.thresholds
    a = chosen.scalars
    chi = pieces(h, d)
    support = Fraction((k + 1) * a + 2, k + a)
    receiver = 2 + Fraction(1, k + 2)
    prove(max(support, receiver) <= chosen.price <= k + 1, "recipient slack")
    prove(chosen.price >= k, "extended crossing")
    missed = h - 2 - (chi - 2) * low
    prove(2 <= missed < d, "wrong shifted residue")
    full = Fraction(chi * (k + 2), k + chi)
    prove(full > chosen.price, "no strict loss when waiting too long")
    for threshold in range(low, high + 1):
        upper = before(h, k, d, threshold)
        prove(upper <= chosen.price, "prior batch")
        tested, bound = crossing(h, k, d, threshold, a, chosen.price)
        key = h, k, d, threshold
        yield "band", key, (upper, support, receiver, bound, tested)
    yield "late", (h, k, d, low - 1), (missed, full, chosen.price)
