"""Exact renewal probabilities and a fractional upper bound under extra skips.

Only cached deep positives appear in a witness stream. All arithmetic is
rational. Work bounds count arithmetic operations rather than bit operations.
"""
from dataclasses import dataclass
from fractions import Fraction


@dataclass(frozen=True)
class Price:
    misses: tuple
    packing: tuple
    dual: tuple
    expected: Fraction
    upper: Fraction


def _stops(sets):
    """For each possible choice, the first later index that lacks it."""
    last = {}
    stops = [None] * len(sets)
    for i in reversed(range(len(sets))):
        ends = []
        for vertex in sets[i]:
            at, stop = last.get(vertex, (None, None))
            if at != i + 1:
                stop = i + 1
            last[vertex] = i, stop
            ends.append(stop)
        if not ends:
            raise ValueError("a cached meeting must have a witness")
        stops[i] = ends
    return stops


def _dual(stops, rewards):
    n = len(stops)
    suffix = [Fraction()] * (n + 1)
    prices = [Fraction()] * n
    for i in reversed(range(n)):
        ends = stops[i]
        covered = sum(suffix[i + 1] - suffix[j] for j in ends) / len(ends)
        prices[i] = max(Fraction(), rewards[i] - covered)
        suffix[i] = suffix[i + 1] + prices[i]
    return tuple(prices)


def _forward(stops, dual=None):
    """Carry earlier mass through its last consecutive common witness."""
    expires = [Fraction()] * (len(stops) + 1)
    live = Fraction()
    result = []
    for i, ends in enumerate(stops):
        live -= expires[i]
        if not 0 <= live <= 1:
            raise ArithmeticError("invalid survival mass")
        amount = 1 - live if dual is None or dual[i] > 0 else Fraction()
        result.append(amount)
        part = amount / len(ends)
        for end in ends:
            expires[end] += part
        live += amount
    return tuple(result)


def price(witnesses, rewards=None):
    """Return exact unguarded cost and a feasible primal-dual pair for skips."""
    stops = _stops([frozenset(row) for row in witnesses])
    rewards = [1] * len(stops) if rewards is None else list(rewards)
    if len(rewards) != len(stops) or any(type(x) is not int or x < 0 for x in rewards):
        raise ValueError("expected one nonnegative integer reward per witness set")
    dual = _dual(stops, rewards)
    misses, packing = _forward(stops), _forward(stops, dual)

    def value(series):
        return sum((cost * x for cost, x in zip(rewards, series, strict=True)), Fraction())

    expected, upper = value(misses), value(packing)
    if upper != sum(dual) or upper < expected:
        raise ArithmeticError("cost does not agree with the survival dual")
    return Price(misses, packing, dual, expected, upper)
