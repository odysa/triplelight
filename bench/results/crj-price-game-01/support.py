"""A necessary arithmetic test for an optimal distribution on at most two plans."""

from fractions import Fraction as Q
from math import gcd, lcm

from audit_price import cost, need


def impossible_pair(p, q, widths, weights):
    """Can a primitive integer direction fit the tight face and pass the modular test?

    True excludes every pair. False is inconclusive. This small enumeration
    is intended for the recorded batches, not arbitrarily large inputs.
    """
    choices = [(w, i) for i, w in enumerate(widths) if gcd(q, p[i]) == 1]
    if not choices or 2 * max(widths) >= q:
        return False
    limit, i = min(choices)
    step = [a * pow(p[i], -1, q) % q for a in p]
    for first in range(1, limit + 1):
        delta = [(s * first + q // 2) % q - q // 2 for s in step]
        if all(abs(d) <= w for d, w in zip(delta, widths, strict=True)):
            if sum(d * w for d, w in zip(delta, weights, strict=True)) == 0:
                return False
    return True


def bracket(cert, floors):
    """Return a proven support lower bound, exhibited size, and target denominator."""
    caps, weights = zip(*cert["dual"], strict=True)
    minima = [floors[k] for k in caps]
    factor = Q(cert["value"])
    target = [b * factor for b in minima]
    q = lcm(*(t.denominator for t in target))
    p = [int(t * q) for t in target]
    support = cert["support"]
    for k, t in zip(caps, target, strict=True):
        need(sum(Q(prob) * cost(h, k) for h, prob in support) == t, "non-tight dual coordinate")
    lower = 1
    if q > 1:
        lower = 2
        if len(support) > 2:
            slack = (factor - 1) * sum(b * w for b, w in zip(minima, weights, strict=True))
            need(slack.denominator == 1, "noninteger charge")
            widths = [int(slack) // w for w in weights]
            if impossible_pair(p, q, widths, weights):
                lower = 3
    need(lower <= len(support), "empty support interval")
    return lower, len(support), q
