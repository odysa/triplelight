"""Independent outgoing-stay DP on linear and pair terms, in eighths."""

from collections import Counter
from itertools import accumulate


def evaluate_polynomial(p, z, direction, step):
    """Expand floors algebraically, using source ordinals and raw endpoints."""
    groups = {}
    for s, d in p.after.items():
        t, word = p.items[d]
        groups.setdefault((t, word % p.w), []).append(s)
    linear, products = Counter(), Counter()
    rhs = 0
    for factor, cuts, tags in direction["rows"]:
        amount = factor * step
        rhs += amount * ((p.slots * len(cuts) + len(tags)) // 2)
        for key, sources in groups.items():
            tag = int(min(sources) in tags)
            odd = 0
            for src in sources:
                weight = sum(p.items[src][0] <= t < key[0] for t in cuts)
                linear[src] += amount * ((weight + tag) // 2)
                odd += weight % 2
            if odd == 2:
                products[key] += amount * (1 - 2 * tag)
    rates = z.copy()
    for t, delta in direction["prices"]:
        rates[t] += step * delta
    assert min(rates) >= 0
    return outgoing(p, rates, linear, products, rhs), max([0, *products.values()])


def outgoing(p, rates, linear, products, rhs):
    """Charge linear stays at the source and products at their common end."""
    assert not p.rows and p.h == 2
    prefix = list(accumulate(rates, initial=0))
    total = -p.slots * sum(rates) - rhs
    for col, timeline in enumerate(p.cohorts):
        best = {0: 0}
        for t, request in timeline.items():
            required = sum(1 << band for band in request)
            actions = [(0, 0)]
            for band, src in request.items():
                if src in p.after:
                    d = p.after[src]
                    fee = prefix[p.items[d][0]] - prefix[t] + 8 * (d in p.taxed)
                    fee += linear.get(src, 0)
                    actions += [
                        (mask | (1 << band), value + fee) for mask, value in actions
                    ]
            after = {}
            for old, cost in best.items():
                rent = min(3, 2 * (required & ~old).bit_count())
                if old == 3:
                    cost += products.get((t, col), 0)
                for keep, charge in actions:
                    new = (old & ~required) | keep
                    trial = cost + charge + 8 * (rent + (keep & ~old).bit_count())
                    if new not in after or trial < after[new]:
                        after[new] = trial
            best = after
        assert set(best) == {0}
        total += best[0]
    return total
