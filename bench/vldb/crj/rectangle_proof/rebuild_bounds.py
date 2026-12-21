"""Finite lower certificates for index policies that may release and rebuild."""
from fractions import Fraction
import json

from .rebuild_worlds import deterministic, stages


def unlimited(root):
    """Uniform deterministic guarantee across four possible continuations."""
    n, mandatory, maximum = root**4, root**5, root**6
    base = 6 * n + 4 * (1 + mandatory)
    # k inactive positive rows cost n-1 extra visits each.
    limit = (3 * base + 5 * n + n - 2) // (n - 1)
    if limit >= n - 1:
        raise ValueError("insufficient room after the mandatory row")
    end = 10 * n + 4 * (mandatory + maximum)
    prices = dict(
        no_activation=Fraction(base + n + limit * (n - 1), 2 * base + 3 * n),
        no_release=Fraction(8 * maximum, end + n + limit * (n - 1)),
        no_rebuild=Fraction(n * (n - 2), 2 * end + 3 * n),
        rebuild=2 - Fraction(2 * (12 + 8 * n) - n, 4 * mandatory),
    )
    return dict(root=root, rows=n, limit=limit, bound=str(min(prices.values())),
                cases={k: str(v) for k, v in prices.items()})


def randomized(n, radix, depth, gamma=1, budget=0):
    """Sum stage inequalities. The budget is an expected number of releases."""
    if min(gamma, depth) < 1 or radix < 2 or n < 2:
        raise ValueError("invalid price or scale")
    count, cumulative = 0, 0
    slope = intercept = Fraction(0)
    clocks = []
    for i in range(1, depth + 1):
        block = radix ** (2 * i - 1)
        count += block
        if count + i > n:
            raise ValueError("stage extends past the last row")
        before = 6 * n + 4 * (i - 1 + cumulative)
        boundary = 2 * n + 4 * count + 8 * (i - 1) + 4 * cumulative
        length = n * radix ** (2 * i)
        cumulative += length
        after = boundary + 8 + 4 * length
        negative = after + 8 * (n - count - i)
        clocks.append([before, boundary, after, negative])
        premium = 2 * n + gamma * after
        extra = (n - 1) * block
        intercept += 1 + Fraction(negative + n, premium) + Fraction(before + n, extra)
        slope += (Fraction(negative + n + (n - 1) * count, premium)
                  + Fraction((1 + gamma) * before + 3 * n, extra))
    bound = max(Fraction(1), (intercept - budget) / slope)
    return dict(n=n, radix=radix, depth=depth, gamma=gamma, budget=budget, bound=str(bound),
                intercept=str(intercept), slope=str(slope), clocks=clocks)


def checks():
    direct = [deterministic(), deterministic(8, 4, 12)]
    staged = []
    for n, radix, depth in ((9, 3, 1), (16, 2, 2), (20, 2, 2)):
        evidence = stages(n, radix, depth)
        if evidence["clocks"] != randomized(n, radix, depth)["clocks"]:
            raise ArithmeticError("formula differs from observed event clocks")
        staged.append(evidence)
    symbolic = [randomized(radix ** (2 * depth), radix, depth, gamma, budget)
                for radix, depth in ((32, 3), (256, 4), (4096, 8))
                for gamma in (1, 2) for budget in (0, 1)]
    return dict(checked_graphs=dict(deterministic=direct, randomized=staged),
                symbolic_only=dict(deterministic=[unlimited(r) for r in (32, 128, 512, 2048)],
                                   randomized=symbolic))


if __name__ == "__main__":
    print(json.dumps(checks(), indent=2, sort_keys=True))
