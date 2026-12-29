"""Histogram-only checks of the fixed-dimension family. No graph materialization."""

from fractions import Fraction
from itertools import combinations, product
from math import factorial, gcd, lcm


def check(ok, context):
    if not ok:
        raise ValueError(context)


def costs(hist):
    return [sum(n * min(k, j) for j, n in enumerate(hist, 1))
            for k in range(1, len(hist) + 1)]


def validate_side(c):
    """Invert the cap transform and check the exact path parity requirements."""
    delta = [a - b for a, b in zip(c, [0] + c)] + [0]
    hist = [a - b for a, b in zip(delta, delta[1:])]
    check(hist[0] >= 2*len(c), hist)
    check(all(a > 0 and a % 2 == 0 for a in hist[:-1]), hist)
    check(hist[-1] > 0 and hist[-1] % 2 == 1, hist)
    check(costs(hist) == c, hist)
    return hist


def two(t, integral):
    if integral:
        check(t >= 23 and t % 2 == 1, t)
        f, r = [22*t + 11, 43*t - 11], [32*t + 11, 33*t - 11]
        return [(f, r)], [1, 1], [Fraction(2*t + 1, 5*t)]
    f, r = [12*t + 5, 18*t + 6], [14*t + 5, 16*t + 4]
    q = Fraction((t + 1)*(12*t + 5), 28*t*t + 21*t + 5)
    return [(f, r)], [t + 1, t], [q]


def higher(d, t, integral):
    m = d - 1
    check(d >= 3 and t % 2 == 0 and t >= 4*d*d, (d, t))
    base = [0] + [2*d + 2]*(d - 2) + [2*d + 3]
    a0 = costs(base)
    z0 = d*a0[m - 1] - sum(a0[:-1])
    base[0] = 2*max(sum(a0), m*z0)
    a = costs(base)
    total = sum(a)
    z = [d*i - sum(a[:-1]) for i in a[:-1]]
    r = list(range(2, m + 1)) + [m*m + 1]
    s = [2*(t + v) for v in r]
    shift = m*(3*m + 1)
    q = m*(t + 1)*total - d*shift
    check(2*sum(r) == shift and d*shift < m*total, shift)
    check(min(z) > 0 and 2*d*m*max(z) <= (2*d - 1)*total, z)
    # A nonzero cross determinant bounds the gcd at every integral parameter.
    factors = [(m*total, m*total - d*shift), (2*m, shift), (1, 1)]
    factors.extend((2, 2*v) for v in r)
    for (u, v), (x, y) in combinations(factors, 2):
        det = u*y - v*x
        check(det and det % gcd(u*t + v, x*t + y) == 0, det)
    blocks, probabilities = [], []
    for i in range(m):
        if integral:
            step = total*s[i]
            f = [(2*total + 1)*(t + 1)*n for n in a]
            f[-1] += d*step
            probabilities.append(Fraction(sum(s)*z[i], total*s[i]))
        else:
            step = s[i]
            f = [(t + 1)*n for n in a]
            f[-1] += 2*d*t
            probabilities.append(Fraction(m*sum(s)*(t + 1)*z[i], q*s[i]))
        change = [step*(1 + (j == i)) for j in range(m)] + [-d*step]
        blocks.append((f, [x + y for x, y in zip(f, change)]))
    return blocks, [1]*d, probabilities


def mixed_cost(mask, lengths, histogram):
    private = sum(x for j, x in enumerate(lengths) if mask >> j & 1)
    counts = [(mask & ((1 << h) - 1)).bit_count() for h in range(2, len(lengths) + 1)]
    return [private + sum(n * min(k, c) for n, c in zip(histogram[1:], counts, strict=True))
            for k in range(1, len(lengths) + 1)]


def matching(f, r):
    """Directly price all proper mixed covers using the allocated private paths."""
    d = len(f)
    fh, rh = validate_side(f), validate_side(r)
    saving, rest = divmod(f[-1] - r[-1], d)
    check(not rest, "pair saving")
    if d == 2:
        savings = [saving - saving % 2, saving + saving % 2]
        private = [fh[0] - 2, 2]
    else:
        check(fh[-1] > (d + 2) * saving, "shared length")
        savings = [saving] * d
        private = [2 * saving + 2] * d
        private[0] += fh[0] - sum(private)
        check(private[0] >= 2 * saving + 2, "private slack")
    reverse = [x - savings[j] - sum(rh[h-1] - fh[h-1] for h in range(max(j+1, 2), d+1))
               for j, x in enumerate(private)]
    check(sum(reverse) == rh[0] and all(v >= 2 and v % 2 == 0 for v in reverse), "split")
    full = (1 << d) - 1
    check(mixed_cost(full, private, fh) == f and mixed_cost(full, reverse, rh) == r, "sides")
    for mask in range(1, full):
        left, right = mixed_cost(full ^ mask, private, fh), mixed_cost(mask, reverse, rh)
        check(all(a+b > c for a, b, c in zip(left, right, r, strict=True)), "mixed cover")


def controls():
    """A bad allocation, inadmissible small scale and a product law with larger period."""
    f = mixed_cost(2, [8, 2], [10, 7])
    r = mixed_cost(1, [2, 16], [18, 1])
    check(f[-1] + r[-1] == 12 < 20, "unbalanced control")
    # The last reverse block of the general family at inadmissible d=3, t=2.
    g = [0, 8, 9]
    raw = costs(g)
    g[0] = 2*max(sum(raw), 2*(3*raw[1] - sum(raw[:2])))
    bad = [3*x+y for x, y in zip(costs(g), (14, 28, 12-42), strict=True)]
    check(bad[-1]-bad[-2] == -31, "negative tail")
    try:
        validate_side(bad)
    except ValueError:
        pass
    else:
        raise ArithmeticError("accepted a negative terminal histogram")
    a, b = higher(3, 36, True)[-1]
    check((a, b) == (Fraction(4029, 6707), Fraction(20145, 28946)), "reverse means")
    check(lcm(a.denominator, b.denominator) == 549974, "minimum period")
    masses = (a*b, a*(1-b), (1-a)*b, (1-a)*(1-b))
    check(lcm(*(x.denominator for x in masses)) == 194140822, "independent product")


def audit(d, t, integral):
    sides, price, probabilities = two(t, integral) if d == 2 else higher(d, t, integral)
    for i, (f, r) in enumerate(sides):
        matching(f, r)
        delta = [y - x for x, y in zip(f, r)]
        check(min(delta[:-1]) > 0 > delta[-1], delta)
        if d >= 3:
            # The projected switch columns must form a positive diagonal matrix.
            projected = [d*x - sum(delta[:-1]) for x in delta[:-1]]
            check(projected[i] == -delta[-1] and projected.count(0) == d - 2, delta)
    check(all(0 < p < 1 for p in probabilities), (d, t, probabilities))
    slots = lcm(*(p.denominator for p in probabilities))
    thresholds = [int(p*slots) for p in probabilities]
    endpoints = sorted({0, slots, *thresholds})
    counts = {tuple(int(lo < k) for k in thresholds): hi - lo
              for lo, hi in zip(endpoints, endpoints[1:])}
    check(sum(counts.values()) == slots, counts)
    for i, k in enumerate(thresholds):
        check(sum(n for p, n in counts.items() if p[i]) == k, thresholds)
    plans = {}
    for state in product(range(2), repeat=d - 1):
        plans[state] = list(map(sum, zip(*(block[i] for block, i in zip(sides, state)))))
    floor = list(map(min, zip(*plans.values())))

    def weight(v):
        return sum(x*y for x, y in zip(price, v))

    values = {weight(c) for c in plans.values()}
    check(len(values) == 1, values)
    ratio = Fraction(values.pop(), weight(floor))
    mean = [ratio*x for x in floor]
    actual = [Fraction(sum(n*plans[p][i] for p, n in counts.items()), slots) for i in range(d)]
    check(actual == mean, (d, t))
    step = [gcd(*(r[j] - f[j] for f, r in sides)) for j in range(d)]
    mean_d = lcm(*(x.denominator for x in mean))
    scalar_d = lcm(*(((x - sum(f[j] for f, r in sides))/step[j]).denominator
                     for j, x in enumerate(mean)))
    check(slots % scalar_d == scalar_d % mean_d == 0, (slots, scalar_d, mean_d))
    work = sum(f[-1] + r[-1] for f, r in sides)
    check(not integral or mean_d == 1, slots)
    check(2*factorial(d)*slots <= work**d, "unrestricted upper bound")
    check(d*factorial(d)*slots <= mean_d*work**(d-1), "positive price upper bound")
    return d, t, d*(d - 1), d*d*(d - 1), d*(d - 1), work, mean_d, scalar_d, slots, len(counts)


def main():
    controls()
    print("case", "caps", "t", "roots_per_side", "product_demands", "matching_demands", "deliveries", "mean_d", "scalar_d", "slots", "nested_support", sep="\t")
    for d in range(2, 9):
        for t in (4*d*d, 1000000):
            print("general", *audit(d, t, False), sep="\t")
            print("integral", *audit(d, t + 7 if d == 2 else t, True), sep="\t")


if __name__ == "__main__":
    main()
