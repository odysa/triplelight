"""Exact one-resident and unlimited-resident oracles for weighted word probes."""
from functools import cache
from itertools import accumulate, product
import json


def parameters(width, counts, credit, price):
    m = len(counts)
    n = m*width
    p = sum(counts)
    q = n-p
    # Each mandatory group has a negative. Incumbent positives may be absent.
    if (price <= 0 or credit < 0 or any(c < 0 or c >= width for c in counts)
            or p <= q+credit+price*counts.count(0)):
        raise ValueError("need forced negative exhaustion and all mandatory groups")
    return m, n, p, q


def optimum(width, counts, credit, price, fixed, resident):
    """Minimize maximum regret and then total cost over all placements.

    A probe's failure leads to the all-unit branch. Success identifies the
    sign immediately. For one resident word every switch pays a fresh load.
    For unlimited memory the first load is the only charge. A fixed-order
    policy may skip mandatory labels but cannot return to skipped groups.
    """
    if resident not in (1, None):
        raise ValueError('one resident word or unlimited retention required')
    m, n, p, q = parameters(width, counts, credit, price)
    groups = tuple(i//width for i in range(n))
    positive = 0
    last = max(g for g, c in enumerate(counts, 1) if c)
    old = [p+price*last]*n
    for i, g in enumerate(groups):
        if i % width < counts[g]:
            positive |= 1 << i
            old[i] = positive.bit_count()+price*(g+1)
    full = (1 << n)-1
    cap = q+credit+price*m

    @cache
    def value(remaining, cache_bits, spent, bound):
        pending = [i for i in range(n) if remaining & (1 << i)]
        if not (remaining & positive and remaining & ~positive):
            regret = spent-min(old[i] for i in pending)
            if bound is None:
                return regret
            return spent*len(pending) if regret <= bound else None
        options = []
        # Every mandatory label in a single group has the same prior
        # cost and the same possible continuations up to relabeling.
        seen = 0
        for i in pending:
            g = groups[i]
            bit = 1 << g
            if not positive & (1 << i):
                if seen & bit:
                    continue
                seen |= bit
            if fixed and not max(0, cache_bits.bit_length()-1) <= g <= cache_bits.bit_length():
                continue
            cost = spent+1+price*int(not cache_bits & bit)
            regret = cost-old[i]
            if cost > cap or bound is not None and regret > bound:
                continue
            memory = bit if resident == 1 else cache_bits | bit
            future = value(remaining ^ (1 << i), memory, cost, bound)
            if future is not None:
                options.append(max(regret, future) if bound is None else cost+future)
        return min(options, default=None)
    # Optimize the maximum first. A local lexicographic choice could
    # discard a useful higher-regret suffix below a binding earlier maximum.
    best = value(full, 0, 0, None)
    if best is None:
        raise AssertionError("mandatory scan must fit")
    total = value(full, 0, 0, best)
    value.cache_clear()
    return best, total


def prediction(width, counts, credit, price, fixed):
    m, n, p, q = parameters(width, counts, credit, price)
    u = next(i for i, v in enumerate(accumulate(counts)) if v > credit)
    first = sum(counts[:u])

    def total(r):
        t = q+r
        groups = [width if i < u else width-c for i, c in enumerate(counts)]
        groups[u] += r-first
        if not fixed:
            groups.sort(reverse=True)
        probes = t*(t+1)//2+(n-t)*t
        words = sum(i*c for i, c in enumerate(groups, 1))+(n-t)*m
        return probes+price*words

    return q-1+price*(m-u-1), total(first), total(credit)


def check():
    games = sparse = complete = partial = 0
    witness = None
    for width, m in ((3, 3), (4, 2), (5, 2), (4, 3), (4, 4)):
        for counts in product(range(width), repeat=m):
            if m == 4 and 0 not in counts:
                continue
            for price in (1, 2, 5):
                for credit in range(2*sum(counts)-m*width-price*counts.count(0)):
                    for fixed in (True, False):
                        args = width, counts, credit, price, fixed
                        worst, full, limited = prediction(*args)
                        for resident in (1, None):
                            exact = optimum(*args, resident)
                            if exact != (worst, min(full, limited)):
                                raise AssertionError((args, resident, exact, worst, full, limited))
                            games += 1
                            sparse += 0 in counts
                            complete += full < limited
                            partial += limited < full
                            if limited < full and witness is None:
                                witness = dict(width=width, counts=counts, credit=credit, price=price,
                                               fixed=fixed, worst=worst, groups=full, interleave=limited)
    return dict(games=games, sparse=sparse, complete=complete, partial=partial,
                tied=games-complete-partial, witness=witness)

if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True, indent=2))
