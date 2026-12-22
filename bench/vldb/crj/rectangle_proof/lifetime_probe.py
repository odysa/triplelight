"""Rank-probe prices for the hidden population of unpriced switches."""
from collections import Counter
from fractions import Fraction
from functools import cache
from math import comb
import json


def exact(k, error):
    """Randomized worst expected probes for exact population, 0 <= error <= 1."""
    return max(0, k-error*(k+1))


def factor(k, base, increment, ratio):
    """Deterministic worst probes, two-sided factor >= 1."""
    return max(0, k-((ratio*ratio-1)*base//increment))


def promise(k, ones, error):
    """Randomized worst expected probes distinguishing zero from exactly ones."""
    if not 1 <= ones <= k or not 0 <= error < Fraction(1, 2):
        raise ValueError("need a positive weight at most k and error below one half")
    count = comb(k, ones)
    target = error*count/(1-error)
    low, high = 0, k-ones+1
    while high > low+1:
        mid = (low+high)//2
        if comb(k-mid, ones) > target:
            low = mid
        else:
            high = mid
    failed = comb(k-low, ones)
    next_failed = comb(k-high, ones)
    mix = Fraction(failed-target, failed-next_failed)
    return (1-error)*(low+mix)


def _prefix(k, base, d, ratio):
    @cache
    def decide(left, hits):
        floor = base+d*hits
        if floor+d*left <= floor*ratio**2:
            return 0
        return 1+max(decide(left-1, hits), decide(left-1, hits+1))

    answer = decide(k, 0)
    decide.cache_clear()
    return answer


def _check(k, stats):
    for q in range(k+1):
        for a in range(q+1):
            upper = Fraction(q+1, k+1)
            posterior = [upper*Fraction(comb(q, a)*comb(k-q, t-a), comb(k, t))
                         for t in range(a, a+k-q+1)]
            if max(posterior) > upper or sum(posterior) != 1:
                raise ArithmeticError("bad posterior")
            stats["populations"] += 1

    for scale in (1, 2, 5):
        for ratio in (Fraction(1), Fraction(11, 10), Fraction(2), Fraction(3)):
            base = scale*k+3
            d = scale+1
            if factor(k, base, d, ratio) != _prefix(k, base, d, ratio):
                raise ArithmeticError("wrong minimax depth")
            stats["factors"] += 1

    for err in (Fraction(0), Fraction(1, 10), Fraction(1, 3)):
        trials = exact(k, err)
        p = trials/k
        if p+(1-p)/(k+1) < 1-err:
            raise ArithmeticError("wrong population mixture")
        for weight in range(1, k+1):
            count = comb(k, weight)
            miss = [Fraction(comb(k-q, weight), count) for q in range(k+1)]
            # Evaluate the best affine minorant of the cost from every adjacent pair.
            dual = []
            for q, f in enumerate(miss[:-1]):
                if f <= miss[q+1]:
                    continue
                b = 1/(f-miss[q+1])
                a = q+b*f
                if any(i < a-b*z for i, z in enumerate(miss)):
                    raise ArithmeticError("bad affine lower bound")
                dual.append((1-err)*a-err*b)
            optimum = promise(k, weight, err)
            if max(dual) != optimum:
                raise ArithmeticError("duality gap")
            paid = optimum/(1-err)
            low = int(paid)
            extra = paid-low
            rate = miss[low]*(1-extra)
            if extra:
                rate += miss[low+1]*extra
            if rate*(1-err) != err:
                raise ArithmeticError("wrong miss error")
            stats["promises"] += 1


def _scale(c, d):
    g = 8192
    k = (g-2)//2
    base = 6*g*c+3*d
    bounds = []
    for ratio in (Fraction(101, 100), Fraction(2)):
        worst = factor(k, base, d, ratio)
        row = dict(ratio=str(ratio), worst=worst)
        if worst:
            weight = k-worst+1
            budget = promise(k, weight, Fraction(1, 3))
            row.update(weight=weight, expected_floor=int(budget))
        bounds.append(row)
    return dict(k=k, base=base, d=d, exact=str(exact(k, Fraction(1, 3))), bounds=bounds)


if __name__ == "__main__":
    stats = Counter()
    for size in range(1, 17):
        _check(size, stats)
    print(json.dumps(dict(checked=stats, scale=[_scale(2192, 5440), _scale(1, 32768**2)]),
                     sort_keys=True, indent=2))
