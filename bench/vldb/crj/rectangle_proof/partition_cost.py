"""Exact rational stopping controls for nonincreasing integral complement sizes."""
from fractions import Fraction


def optimum(prices):
    return min([len(prices), *(t+h for t, h in enumerate(prices))])


def trigger(prices):
    for t, h in enumerate(prices):
        if h <= t+1:
            return t, t+h
    return len(prices), len(prices)


def factor(size):
    return Fraction(size**size, size**size-(size-1)**size) if size else Fraction(1)


def update(previous, price, ratio):
    if price <= 1:
        return Fraction(1)
    return min(Fraction(1), previous+(ratio-1+previous)/(price-1))


class Quantile:
    """Single fixed quantile per strip, for tiny exact controls."""
    def __init__(self, threshold):
        if not 0 < threshold <= 1:
            raise ValueError("expected a threshold in (0,1]")
        self.threshold = threshold

    def __call__(self, spent, remaining):
        if not spent:
            self.cdf = Fraction(0)
            self.ratio = factor(remaining)
        self.cdf = update(self.cdf, remaining, self.ratio)
        return self.cdf >= self.threshold


def expected(prices):
    if not prices:
        return Fraction(0)
    ratio = factor(prices[0])
    cost = cdf = Fraction(0)
    for t, price in enumerate(prices):
        current = update(cdf, price, ratio)
        if price*(current-cdf)+(1-current) > ratio:
            raise ArithmeticError("per-step charge exceeded")
        cost += (t+price)*(current-cdf)
        cdf = current
    return cost+len(prices)*(1-cdf)


def lower(size):
    """Equalizing horizon law against an arbitrary deterministic buy date."""
    q = Fraction(size-1, size)
    law = {day: q**(day-1)/size for day in range(1, size)}
    law[2*size-1] = q**(size-1)
    offline = sum(p*min(day, size) for day, p in law.items())
    policies = []
    for spent in range(2*size):
        value = sum(p*(day if day <= spent else spent+size) for day, p in law.items())
        policies.append(value)
    if sum(law.values()) != 1 or min(policies) != size or size/offline != factor(size):
        raise ArithmeticError("finite lower bound")
    return dict(size=size, laws=len(law), policies=len(policies), optimum=str(offline),
                minimum=str(min(policies)), ratio=str(factor(size)))
