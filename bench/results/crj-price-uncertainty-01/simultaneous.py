"""Robust prices for retained prefixes. Integer and rational arithmetic only."""

from fractions import Fraction as Q
from typing import NamedTuple


class Lottery(NamedTuple):
    left: tuple[int, int]
    right: tuple[int, int]
    probability_left: Q
    ratio: Q
    price: Q
    calls: int


def endpoints(r, u, e):
    """Upper factors and the probability of choosing an E-minimizer."""
    assert 1 <= r and 0 <= u <= e <= r * u
    if u == 0 or r == 1:
        return Q(1), Q(1), Q(1)
    x, y = Q(e, u), Q(r * u, e)
    p = (y - 1) / (x + y - 2)
    v = p * x + 1 - p
    assert v == p + (1 - p) * y
    return min(x, y), v, p


def exact_lottery(minimize, n):
    """Solve the linear-price game. minimize(a,b) returns a minimizing (U,E).

    n bounds all deliveries. Keep the original plans with the returned costs
    if the lottery is to be executed. Any tie rule works. No concave-price
    optimality is asserted for this lottery.
    """
    assert isinstance(n, int) and n >= 0
    calls = 0

    def ask(price):
        nonlocal calls
        calls += 1
        a, d = price.as_integer_ratio()
        u, e = minimize(a, d - a)
        assert type(u) is type(e) is int and 0 <= u <= e <= n and bool(u) == bool(e)
        return u, e

    low, high = Q(0), Q(1)
    left, right = ask(low), ask(high)
    u, e = right[0], left[1]
    if not u:
        assert not e
        return Lottery(left, left, Q(1), Q(1), low, calls)

    def imbalance(point):
        return e * point[0] - u * point[1]

    for point, price in [(left, low), (right, high)]:
        if not imbalance(point):
            return Lottery(point, point, Q(1), Q(1), price, calls)

    # Distinct intersections of the lines E + price*(U-E) have spacing >= 1/n².
    for _ in range((n * n).bit_length()):
        price = (low + high) / 2
        point = ask(price)
        if imbalance(point) > 0:
            left, low = point, price
        elif imbalance(point) < 0:
            right, high = point, price
        else:
            return Lottery(point, point, Q(1), Q(point[0], u), price, calls)

    assert imbalance(left) > 0 > imbalance(right)
    de, du = right[1] - left[1], left[0] - right[0]
    price = Q(de, de + du)
    assert low <= price <= high
    p = Q(-imbalance(right), imbalance(left) - imbalance(right))
    factor = (p * left[0] + (1 - p) * right[0]) / u
    return Lottery(left, right, p, factor, price, calls)
