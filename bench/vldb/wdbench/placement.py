"""Call-budget schedules and admissible disjoint context prices for a bounded interval search."""
from bisect import bisect_right
from collections import defaultdict
from functools import lru_cache

from audit_pack import require


BASE = 220
CEILING = 128 << 10
CAP = 500_000
GOALS = ("terminal", "prefix")


def dominates(left, right):
    return left[0] <= right[0] and left[1] <= right[1] and left[2] >= right[2]


class Skyline:
    """One endpoint pair. Less call debt and greater gain are simultaneously preferable."""

    def __init__(self):
        self.items = []

    def includes(self, item):
        return any(dominates(old, item) for old in self.items)

    def add(self, item):
        delta, peak, saving, _ = item
        if (delta >= 0 and not saving) or self.includes(item):
            return
        require(peak >= max(delta, 0) and saving >= 0, "impossible cumulative charge")
        self.items = [v for v in self.items if not dominates(item, v)]
        self.items.append(item)

    def rows(self):
        return sorted(self.items)


def intersect(uncertain, prior):
    """Combine two upper bounds on the same unknown individual lifetime."""
    result = Skyline()
    for delta, peak, saved, _ in uncertain:
        for cost, amount, _ in prior:
            result.add((max(delta, cost), max(peak, cost), min(saved, amount), 0))
    return result.rows()


def profile(rows, size, budget, safe=False, reverse=False):
    """Nondominated plans of all intervals completed before each position."""
    require(not (safe and reverse), "peak charges have a direction")
    ending = defaultdict(list)
    for (i, j), offers in rows.items():
        require(0 <= i < j < size, "invalid lifetime")
        a, b = (size-1-j, size-1-i) if reverse else (i, j)
        ending[b].append((a, offers))
    plans = [{0: (0, ())}]
    for b in range(size):
        candidates = plans[-1].copy()
        for a, options in ending[b]:
            for d, p, v, q in options:
                for balance, (value, path) in plans[a].items():
                    if (safe and balance+p > 0) or balance+d > budget:
                        continue
                    after = balance+d
                    require(after >= -budget, "excess call reduction")
                    if after not in candidates or value+v > candidates[after][0]:
                        candidates[after] = value+v, path+((a, b, d, p, v, q),)
        best, frontier = -1, {}
        for cost in sorted(candidates):
            if candidates[cost][0] > best:
                best = candidates[cost][0]
                frontier[cost] = candidates[cost]
        plans.append(frontier)
    return plans


def optimum(rows, size, budget=BASE):
    result = {}
    for goal in GOALS:
        choices = profile(rows, size, budget, safe=goal == "prefix")[-1]
        feasible = [q for q in choices if q < 0]
        decision = None
        if feasible:
            cost = max(feasible)
            value, steps = choices[cost]
            debt = peak = 0
            for _, _, d, p, _, _ in steps:
                peak = max(peak, debt+p)
                debt += d
            require(debt == cost and (goal == "terminal" or peak == 0), "unfunded plan")
            decision = dict(saved=value, calls=budget+cost, peak=peak, steps=steps)
        result[goal] = decision
    return result


def gain(plan):
    return plan["saved"] if plan else -1


class Context:
    """Best optimistic disjoint schedule outside a nominated lifetime."""

    def __init__(self, prior, size, budget):
        self.size = size
        values = {pair: [(d, max(0, d), v, 0) for d,v,_ in options] for pair,options in prior.items()}
        self.left = profile(values, size, budget)
        self.right = profile(values, size, budget, reverse=True)

    def worth(self, pair, incumbent):
        terminal = gain(incumbent["terminal"])
        prefix = gain(incumbent["prefix"])
        a, b = pair
        left = self.left[a]
        right = self.right[self.size-1-b]
        charges = sorted(right)

        @lru_cache(maxsize=4096)
        def bound(d, p):
            free = protected = None
            for expense, (bytes_left, _) in left.items():
                pos = bisect_right(charges, -1-d-expense)
                if pos:
                    offer = bytes_left+right[charges[pos-1]][0]
                    free = offer if free is None else max(free, offer)
                    if expense+p <= 0:
                        protected = offer if protected is None else max(protected, offer)
            return free, protected

        def useful(row):
            d, p, value, _ = row
            free, protected = bound(d, p)
            return ((free is not None and value+free > terminal)
                    or (protected is not None and value+protected > prefix))
        return useful
