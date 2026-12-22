"""Static choice of a causal deterministic policy for empty support."""

from fractions import Fraction
from typing import NamedTuple

from .batch_cap import HEAD, pieces
from .batch_edge import prices


class Choice(NamedTuple):
    price: Fraction
    rules: tuple[str, ...]
    scalars: int
    thresholds: tuple[int, ...]


def select(h, k, d):
    if any(type(x) is not int or x <= 0 for x in (h, k, d)) or d > h:
        raise ValueError("positive h,k and 1 <= d <= h required")
    chi = pieces(h, d)
    options = {"single": Fraction(h * (k + 1), k + h)}
    scalars = 0
    thresholds = ()
    if k == 1:
        options["largest"] = Fraction(2 * chi, 1 + chi)
    elif d > 1:
        options["largest"] = max(prices(h, k, d).values())
        if chi >= 3:
            r = chi - 2
            a = h - 2 - r * d
            if a >= 2:
                scalars = a
                thresholds = d + (a - 2) // r, d + a
            elif (k, chi, a) == (2, 3, 1) and d >= 3:
                scalars = 1
                thresholds = d, d
            if scalars:
                m = chi + scalars - 1
                options["onset"] = Fraction(m * (k + 2) - scalars, k + m)
    price = min(options.values())
    rules = tuple(key for key, value in options.items() if value == price)
    if "onset" not in rules:
        return Choice(price, rules, 0, ())
    return Choice(price, rules, scalars, thresholds)


def policy(profile, d, threshold, count):
    """Choose each new cut using only its current readiness and past scan count."""
    online = profile.augment(d)
    cuts = []
    remaining = None
    i = 0
    while i < online.n:
        allowance = (online.budget - online.entry * online.ready[i]) // HEAD
        if remaining is None and allowance <= threshold:
            remaining = count
        if remaining:
            i += 1
            remaining -= 1
        else:
            i = online.last(i)
        cuts.append(i)
    return tuple(cuts)
