"""Certificates for arbitrary occurrence assignments. All scores use integer arithmetic."""

from collections import Counter
from math import isqrt

from bound import SCALE, cube_root, natural


def _pair(a, b, cap):
    """B times the raised two-coordinate price for a >= b, rounded down."""
    return a + cap * b if a > cap * b else isqrt(4 * cap * a * b)


def scores(values, cap, tiny=False):
    """For one, two or three pages. Each value has scale B times the input scale."""
    a, b, c = sorted(values, reverse=True)
    if tiny and cap <= 3:
        # A page with at most three items can save at most m - 1 visits.
        return a + cap * (b + c), a + b + cap * c, a + b + c
    if a > cap * b:
        intact = a + cap * (b + c)
    elif a * b > cap * c * c:
        intact = _pair(a, b, cap) + cap * c
    else:
        intact = cube_root(27 * cap * cap * a * b * c)
    return intact, a + _pair(b, c, cap), a + b + c


def curve(problem, prices, *, tiny=False):
    """Yield the certified cost for each R from 0 to 2n."""
    if prices.keys() != problem.weight.keys():
        raise ValueError("incomplete list of prefix prices")
    cap = problem.capacity
    denom = SCALE * cap
    bill = 0
    for q, weight in problem.weight.items():
        residual = weight * SCALE - natural(prices[q])
        if residual < 0:
            raise ValueError("overspent demand")
        bill += residual * cap * problem.minimum[q]
    discounts = []
    for row in problem.legs:
        a, d, e = scores([prices[q] for q in row], cap, tiny)
        if not a - d >= d - e >= 0:
            raise ArithmeticError("non-concave copy loss")
        bill += a
        discounts.extend((a - d, d - e))
    yield (bill + denom - 1) // denom
    for discount in sorted(discounts, reverse=True):
        bill -= discount
        yield (bill + denom - 1) // denom


def active(split):
    return {q: x + y for q, (x, y) in split.items()}


def _rates(cap, size, axes):
    """Best fractional upper bound on per-occurrence savings over allowed page sizes."""
    best, length = 0, 1
    for m in range(1, min(cap, size) + 1):
        if axes == 1:
            touches = 1
        elif axes == 2:
            touches = isqrt(4 * m - 1) + 1
        else:
            touches = cube_root(27 * m * m - 1) + 1
        saves = axes * m - touches
        if saves * length > best * m:
            best, length = saves, m
    return best, length


def layers(problem, budgets):
    """Upper bound visit savings by a threshold sweep. No price selection required."""
    budgets = list(map(natural, budgets))
    cap = problem.capacity
    degree = Counter(q for row in problem.legs for q in row)
    full = sum(problem.weight[q] * d for q, d in degree.items())
    answer = [full] * len(budgets)
    event = {}

    def add(weight, mask, visits, gains, items):
        if weight == 0:
            return
        if weight not in event:
            event[weight] = [[0, 0, 0] for _ in range(8)]
        bucket = event[weight][mask]
        bucket[0] += visits
        bucket[1] += gains
        bucket[2] += items

    # A never-shared prefix cannot contribute any savings.
    support = {q: problem.weight[q] if d > problem.minimum[q] else 0
               for q, d in degree.items()}
    for mask in range(1, 8):
        axes = [j for j in range(3) if (1 << j) & mask]
        for q, d in degree.items():
            if q[0] in axes:
                add(support[q], mask, d, d - problem.minimum[q], 0)
        for row in problem.legs:
            add(max(support[row[j]] for j in axes), mask, 0, 0, 1)

    ratios = {i: _rates(cap, len(problem.edges), i) for i in range(1, 4)}
    totals = [[0, 0, 0] for _ in range(8)]
    levels = sorted(event, reverse=True) + [0]
    for high, low in zip(levels, levels[1:]):
        for mask, entries in enumerate(event[high]):
            for col, value in enumerate(entries):
                totals[mask][col] += value
        top = totals[7][1]
        for j, extra in enumerate(budgets):
            savings = top
            for mask in range(1, 8):
                d, limit, n = totals[mask]
                num, den = ratios[mask.bit_count()]
                gain = min(limit, num * min(n + extra, d) // den, num * n // den + extra)
                savings = min(savings, top - limit + gain)
            answer[j] -= (high - low) * savings
    return answer
