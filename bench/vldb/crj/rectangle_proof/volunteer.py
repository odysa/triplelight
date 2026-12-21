"""Exact prices for irreversibly granting bits on a fixed assignment stream."""
from fractions import Fraction
from math import comb


def volunteer(support, threshold):
    if threshold <= 0:
        raise ValueError("positive threshold required")
    if support <= threshold:
        return Fraction(0)
    return 1 - Fraction(threshold, support)


def overflow(probabilities, width):
    """Exact tail of independent offers via a truncated Bernoulli polynomial."""
    if width < 1:
        raise ValueError("positive width required")
    counts, total = [1] + [0] * (width - 1), 1
    for p in probabilities:
        a, b = p.numerator, p.denominator
        if not 0 <= a <= b:
            raise ValueError("invalid offer probability")
        if not a:
            continue
        for k in range(width - 1, 0, -1):
            counts[k] = counts[k] * (b - a) + counts[k - 1] * a
        counts[0] *= b - a
        total *= b
    return Fraction(total - sum(counts), total)


def balanced(population, rivals, threshold):
    """Every rival is active. Use supports differing by at most one."""
    if rivals < 1 or population // rivals <= threshold:
        raise ValueError("need at least one active rival")
    x, r = divmod(population, rivals)
    return [volunteer(x, threshold)] * (rivals - r) + [volunteer(x + 1, threshold)] * r


def finite(population, width, threshold):
    """Exact worst price for one fixed fact and an integer budget."""
    if not 1 <= width <= population:
        raise ValueError("invalid width")
    step = int(threshold) + 1
    best = (Fraction(0), 0, 0)
    for support in range(1, population + 1):
        candidate = volunteer(support, threshold)
        best = max(best, (support * (1 - candidate), support, 0))
        if candidate:
            for rivals in range(width, (population - support) // step + 1):
                ps = balanced(population - support, rivals, threshold)
                price = support * (1 - candidate * (1 - overflow(ps, width)))
                best = max(best, (price, support, rivals))
    return best


def _tail_and_density(p, m, w):
    """Binomial survival function and derivative with respect to p."""
    a, b = p.numerator, p.denominator
    num = comb(m, w) * a**w * (b - a)**(m - w)
    den = b**m
    total = num
    density = Fraction(w * num * b, den * a)
    for i in range(w, m):
        num = num * (m - i) * a // ((i + 1) * (b - a))
        total += num
    return Fraction(total, den), density


def continuous(width, scale, iterations=22):
    """Bracket the supremum as a fraction of N, using rational arithmetic only."""
    tau = Fraction(scale, 4 * width)
    if not 0 < tau < 1 or width < 1 or iterations < 1:
        raise ValueError("invalid continuous envelope")
    lower, upper, witness = tau, tau, None
    for m in range(width, int(1 / tau)):
        lo, hi = tau, 1 - m * tau
        if lo >= hi:
            break
        for _ in range(iterations):
            x = (lo + hi) / 2
            p = 1 - m * tau / (1 - x)
            tail, derivative = _tail_and_density(p, m, width)
            value = tau + (x - tau) * tail
            if value > lower:
                lower, witness = value, (m, x)
            if tail > (x - tau) * m * tau * derivative / (1 - x)**2:
                lo = x
            else:
                hi = x
        p = 1 - m * tau / (1 - lo)
        tail, _ = _tail_and_density(p, m, width)
        upper = max(upper, tau + (hi - tau) * tail)
    return lower, upper, witness


def staged(width, owners, initial, extra):
    """Two-stage lower bound with hidden extension of one of the owners."""
    if owners <= width or min(initial, extra, width) <= 0:
        raise ValueError("invalid two-stage roster")
    surplus = owners - width
    denominator = owners * (Fraction(1, initial + extra) + Fraction(surplus, initial))
    return surplus * (surplus + 1) / denominator
