"""Exact finite game for choosing one rooted search plan before seeing a cell price."""

from fractions import Fraction as Q
from itertools import pairwise
from math import gcd, lcm


def cost(histogram, k):
    return sum(min(k, m) * n for m, n in histogram)


def evaluate(histogram, prices):
    return sum(w * cost(histogram, k) for k, w in prices)


def check(condition, problem):
    if not condition:
        raise ArithmeticError(problem)


def saddle(curves, best):
    """Solve a restricted game by exact packing with Bland's pivot order.

    Maximize sum x subject to sum_i x_i C_k(i) <= best[k]. After
    normalization, x is a lottery over plans. Slack reduced costs
    certify the opposite side, a nonnegative linear combination of caps.
    """
    caps, n, m = sorted(best), len(curves), len(best)
    basis = [n + i for i in range(m)]
    table = []
    for i, k in enumerate(caps):
        table.append([Q(cost(h, k)) for h in curves] + [Q(i == j) for j in range(m)] + [Q(best[k])])
    prices = [Q(-1)] * n + [Q(0)] * (m + 1)
    while True:
        entering = next((j for j, v in enumerate(prices[:-1]) if v < 0), None)
        if entering is None:
            break
        _, _, leave = min(
            (row[-1] / row[entering], basis[i], i) for i, row in enumerate(table) if row[entering] > 0
        )
        pivot = table[leave]
        scale = pivot[entering]
        pivot[:] = [v / scale for v in pivot]
        basis[leave] = entering
        for row in [*table, prices]:
            if row is pivot or not row[entering]:
                continue
            factor = row[entering]
            row[:] = [x - factor * y for x, y in zip(row, pivot, strict=True)]
    total = prices[-1]
    support = {curves[j]: table[i][-1] / total for i, j in enumerate(basis) if j < n and table[i][-1]}
    dual = dict(zip(caps, prices[n:-1], strict=True))
    scale = lcm(*(v.denominator for v in dual.values()))
    ints = {k: int(v * scale) for k, v in dual.items() if v}
    divisor = gcd(*ints.values())
    weights = tuple((k, w // divisor) for k, w in ints.items())
    value = 1 / total
    check(all(x > 0 for x in support.values()) and sum(support.values()) == 1, "invalid support")
    check(all(w > 0 for _, w in weights), "negative dual")
    check(
        all(sum(x * cost(h, k) for h, x in support.items()) <= value * best[k] for k in caps),
        "infeasible lottery",
    )
    check(
        min(evaluate(h, weights) for h in curves) == value * sum(w * best[k] for k, w in weights),
        "duality gap in restricted game",
    )
    return value, support, weights


def robust(oracle, roots, *, all_caps=True, limit=256):
    """Add a cheaper plan or a violated price, retaining every query to the cut oracle."""
    if roots < 1:
        raise ValueError("at least one root is required")
    offered, best, calls = {}, {}, {}
    history = []

    def query(weights):
        if weights not in calls:
            if len(calls) >= limit:
                raise RuntimeError("oracle budget")
            h = oracle(weights)
            check(bool(h) and all(1 <= m <= roots and n > 0 for m, n in h), "empty or malformed plan")
            check(all(m < j for (m, _), (j, _) in pairwise(h)), "unsorted histogram")
            calls[weights] = h
            offered[h] = None
            if len(weights) == 1:
                k, w = weights[0]
                check(w == 1, "unnormalized unit price")
                best[k] = cost(h, k)
        return calls[weights]

    # Start with the two extreme objectives, reading deliveries first.
    query(((roots, 1),))
    query(((1, 1),))
    while True:
        curves = list(offered)
        value, support, weights = saddle(curves, best)
        history.append((len(curves), len(best), str(value)))
        h = query(weights)
        threshold = value * sum(best[k] * w for k, w in weights)
        if evaluate(h, weights) < threshold:
            check(h not in curves, "repeated improving column")
            continue
        check(evaluate(h, weights) == threshold, "oracle missed a feasible column")
        if all_caps:
            # A plan's cost is affine between multiplicities. The minimum
            # of concave cost curves is concave. A chord of known optima
            # thus lower bounds a missing cap even when the minimizer changes.
            breaks = sorted({k for h in support for k, _ in h} - set(best))
            for k in breaks:
                left = max(j for j in best if j < k)
                right = min(j for j in best if j > k)
                expected = sum(p * cost(h, k) for h, p in support.items())
                floor = Q((right - k) * best[left] + (k - left) * best[right], right - left)
                if expected > value * floor:
                    query(((k, 1),))
                    if expected > value * best[k]:
                        break
            else:
                break
            continue
        break
    return dict(
        value=str(value),
        support=[(h, str(q)) for h, q in support.items()],
        dual=weights,
        floors=sorted(best.items()),
        history=history,
        calls=tuple(calls.items()),
    )
