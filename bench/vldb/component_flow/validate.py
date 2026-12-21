"""Independent finite checks for both oracles and the skip DAG."""

from fractions import Fraction
from math import inf

from . import model, oracle


def subset_cuts(instance, whole):
    """Try every possible cut pattern, then every single-block witness.
    These checks avoid both the suffix recurrence and binary search.
    """
    x = instance.centers()
    n = len(instance.primary)
    if not x:
        return n
    best = inf
    for mask in range(1 << (len(x) - 1)):
        start = 0
        cost = n
        for i, key in enumerate(x):
            if i < len(x) - 1 and not mask >> i & 1:
                continue
            ends = [next((z for z in row if z >= x[start]), inf) for row in instance.fixed]
            if i == len(x) - 1 and inf in ends:
                cost += 1
                break
            allowed = x[i + 1] if i < len(x) - 1 and whole else inf
            if not any(key < end <= allowed for end in ends):
                cost = inf
                break
            cost += 1 + sum(any(x[start] <= t <= key for t in row) for row in instance.primary)
            start = i + 1
        best = min(best, cost)
    return best


def coin_tree(instance, p):
    """Branch on every applicable coin without merging equal states.
    Maintain explicit primary cursor offsets and force a serial scan.
    """

    def visit(indices, last, eligible):
        heads = [row[j] if j < len(row) else inf for j, row in zip(indices, instance.primary)]
        c = min(heads)
        if c == inf:
            return Fraction(0)
        witness = None
        end = c
        for j, row in enumerate(instance.fixed):
            if j == last:
                continue
            y = next((t for t in row if t >= c), inf)
            if y > end:
                end, witness = y, j
        q = p if eligible and end > c else Fraction(0)

        def suffix(y, w):
            if y == inf:
                return Fraction(0)
            if y <= c:
                raise ValueError("supported center")
            nxt = list(indices)
            moved = []
            for i, row in enumerate(instance.primary):
                if heads[i] < y:
                    moved.append(heads[i])
                    while nxt[i] < len(row) and row[nxt[i]] < y:
                        nxt[i] += 1
            return len(moved) + visit(nxt, w, min(moved) < max(moved))

        value = q * (len(instance.fixed) - 1 + suffix(end, witness)) if q else 0
        if q < 1:
            if last is not None:
                y = next((t for t in instance.fixed[last] if t >= c), inf)
                if y > end or y == end and witness is not None and last < witness:
                    end, witness = y, last
            value += (1 - q) * (len(instance.fixed) + suffix(end, witness))
        return value

    n = len(instance.primary)
    return n + visit([0] * n, None, False)


def prove(condition, message):
    if not condition:
        raise ValueError(message)


def comparator(instance, small):
    relaxed = oracle.optimum(instance)
    exact = oracle.exhaustive(instance)
    strict = oracle.exhaustive(instance, whole=True)
    prove(relaxed == exact <= strict, "weighted oracle disagreement")
    if small:
        prove(
            relaxed == subset_cuts(instance, False) and strict == subset_cuts(instance, True),
            "all-cuts disagreement",
        )
    return relaxed, strict


def stochastic(instance, small, relaxed):
    n, k = len(instance.primary), len(instance.fixed)
    probabilities = (Fraction(0), Fraction(1), Fraction(1, k + 1), model.probability(n, k))
    costs = []
    for p in probabilities:
        value = model.expected(instance, p)
        if small:
            prove(value == coin_tree(instance, p), "coin-tree disagreement")
        costs.append(value)
    prove(costs[-1] <= relaxed * model.ratio(n, k), "skip bound")
    prove(costs[0] == model.sweep(instance, (k,)).cost, "zero skip and full exposure")
    return costs


def deterministic(instance, sizes, hit, relaxed, strict):
    scalar = model.sweep(instance, sizes, scalar=True)
    aligned = model.sweep(instance, sizes)
    prove(scalar.hit == aligned.hit == hit, "first-hit disagreement")
    prove(
        all(a <= b for a, b in zip(aligned.primary + aligned.fixed, scalar.primary + scalar.fixed)),
        "persistent cyclic dominance",
    )
    n, k, m = len(instance.primary), len(instance.fixed), len(sizes)
    if hit is None:
        beta = m + int(n > 1 and k > m)
        prove(strict <= aligned.cost and 2 * aligned.cost <= (k + beta) * relaxed, "group ratio")
    return scalar, aligned


def formula(family, instance, sizes, relaxed, strict, reset, aligned):
    n, k, m = len(instance.primary), len(instance.fixed), len(sizes)
    if family == "serial":
        prove(relaxed == strict == n + 1 and aligned.cost == n * m + k, "serial construction")
    if family == "static":
        prove(
            relaxed == strict == 2 and reset.cost == 2 * len(instance.primary[0]) + 1, "reset construction"
        )
    if family == "alternating":
        length = (len(instance.centers()) + 1) // (m + 1)
        prove(
            strict <= n + 2 * length and aligned.cost == n + (k + m + 1) * length - 1,
            "alternating construction",
        )
