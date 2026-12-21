"""Offline regret certificates for a fixed POS layout and a budget of hot frames.

Costs exposed to callers are integers. A name ending in _2 means twice a
cost or price, keeping all half-integral marginal gains exact.
"""
from dataclasses import dataclass
from itertools import accumulate


@dataclass(frozen=True)
class Action:
    kind: str
    stored: int
    requested: int
    calls: int

    @property
    def cost(self):
        return self.stored + self.requested


def _slots(gains, cap):
    """Allocate one budget exactly from nonnegative marginal gain pairs."""
    units, pairs = [], []
    for i, (a, b) in enumerate(gains):
        if a >= b:
            units.extend(((a, i), (b, i)))
        else:
            pairs.append((a + b, i, a, b))
    units.sort(key=lambda x: -x[0])
    pairs.sort(key=lambda x: -x[0])
    single = list(accumulate((g for g, _ in units), initial=0))
    # With increasing marginals two partial pairs are dominated by a
    # complete pair. For each number k of complete pairs, admit either
    # no partial pair or the best partial one on either side of the cut.
    n = len(pairs)
    unused = [None] * n
    for k in reversed(range(n)):
        _, i, a, _ = pairs[k]
        unused[k] = (a, i) if k == n - 1 else max((a, i), unused[k + 1])
    best, prefix, removable = -1, 0, None
    for k in range(n + 1):
        left = cap - 2 * k
        if 0 <= left < len(single) and prefix + single[left] > best:
            best = prefix + single[left]
            choice = left, k, None
        if k == n:
            break
        gain, i, _, b = pairs[k]
        removable = (b, i) if k == 0 else min(removable, (b, i))
        if 0 <= left - 1 < len(single):
            add, extra = unused[k]
            loss, dropped = removable
            value, full, half = max((add, k, extra), (gain - loss, k + 1, dropped))
            value += prefix + single[left - 1]
            if value > best:
                best = value
                choice = left - 1, full, half
        prefix += gain
    count, full, half = choice
    result = [0] * len(gains)
    for _, i in units[:count]:
        result[i] += 1
    for _, i, _, _ in pairs[:full]:
        result[i] = 2
    if half is not None:
        result[half] = 1
    return result


def _levels(menu, value):
    """Best action with an allowance of at most zero, one or two calls."""
    choices = [None] * 3
    for a in menu:
        rank = value(a), a.calls, a.requested, a.stored, a.kind
        if choices[a.calls] is None or rank < choices[a.calls][0]:
            choices[a.calls] = rank, a
    for k in (1, 2):
        if choices[k] is None or choices[k - 1][0] < choices[k][0]:
            choices[k] = choices[k - 1]
    (x, _), (y, _), (z, _) = choices
    return (x[0] - y[0], y[0] - z[0]), choices


def allocate(menus, cap, value):
    """Minimize an additive cost. Every menu needs a zero-call fallback."""
    if not 0 <= cap <= 2 * len(menus):
        raise ValueError("call budget outside the menu")
    gains, levels = [], []
    for i, menu in enumerate(menus):
        pair, options = _levels(menu, lambda a: value(i, a))
        gains.append(pair)
        levels.append(options)
    choices = [menu[k] for menu, k in zip(levels, _slots(gains, cap), strict=True)]
    return sum(rank[0] for rank, _ in choices), [a for _, a in choices]


@dataclass(frozen=True)
class _Curve:
    """Intercept, concavified gains and loss for one split pair, all doubled."""
    base: int
    high: int
    low: int
    loss: int

    def minimum(self, price):
        return self.base - max(0, self.high - price) - max(0, self.low - price)


def _curve(menu, burst):
    (a, b), levels = _levels(menu, lambda x: x.cost + burst * x.requested)
    base = 2 * levels[0][0][0]
    if a >= b:
        return _Curve(base, 2 * a, 2 * b, 0)
    return _Curve(base, a + b, a + b, b - a)


def _top(values, count):
    return sum(sorted((x for x in values if x > 0), reverse=True)[:count])


def _price_band(curves, cap, hot):
    """At most 2*hot marginal slots are replaced in a scenario."""
    plain = sorted((v for a, _ in curves for v in (a.high, a.low)), reverse=True)
    loss = {0: 0}
    for row in curves:
        for a in row:
            loss[a.high] = max(loss.get(a.high, 0), a.loss)
            loss.setdefault(a.low, 0)
    if cap == 0:
        return max(loss), {max(loss): 0}
    if cap == len(plain):
        return 0, {0: 0}
    low = plain[cap + 2 * hot - 1] if cap + 2 * hot <= len(plain) else 0
    high = plain[cap - 2 * hot - 1] if cap > 2 * hot else max(loss)
    return plain[cap - 1], {p: r for p, r in loss.items() if low <= p <= high}


@dataclass(frozen=True)
class Toll:
    price_2: int
    error_2: int
    probes: int
    base_2: int
    increments_2: tuple


class Scenarios:
    """One shared call cap and up to 'hot' frames with 'burst' extra misses."""

    def __init__(self, menus, cap, hot, burst):
        if not menus or any(type(x) is not int for x in (cap, hot, burst)) or not (
                0 <= cap <= 2 * len(menus) and 0 <= hot <= len(menus) and burst >= 0):
            raise ValueError("invalid scenario budget")
        for menu in menus:
            if not any(a.calls == 0 for a in menu) or any(
                    any(type(x) is not int for x in (a.calls, a.stored, a.requested))
                    or a.calls not in (0, 1, 2) or not 0 <= a.stored <= a.requested for a in menu):
                raise ValueError("invalid frame or missing fallback")
        self.menus = menus
        self.cap, self.hot, self.burst = cap, hot, burst
        self.curves = [(_curve(m, 0), _curve(m, burst)) for m in menus]
        self.price, self._band = _price_band(self.curves, cap, hot)

    def toll(self, price=None):
        """Uniform error bound for a fixed doubled donor price."""
        if price is None:
            price = self.price
        if type(price) is not int or price < 0:
            raise ValueError("invalid donor price")
        cold = [a.minimum(price) for a, _ in self.curves]
        inc = tuple(b.minimum(price) - x for (_, b), x in zip(self.curves, cold, strict=True))
        base = sum(cold) - self.cap * price
        error = 0
        for other, loss in self._band.items():
            if other == price:
                error = max(error, loss)
                continue
            # Max over scenarios of the dual change at this price. Loss
            # covers at most one split increasing pair at the optimum.
            change = loss - other * self.cap - base
            extra = []
            for (a, b), delta in zip(self.curves, inc, strict=True):
                x = a.minimum(other)
                change += x
                extra.append(b.minimum(other) - x - delta)
            error = max(error, change + _top(extra, self.hot))
        return Toll(price, error, len(self._band), base, inc)

    def optimum(self, shock):
        return allocate(self.menus, self.cap, lambda i, a: a.cost + (
            self.burst * a.requested if i in shock else 0))

    def assess(self, plan, toll):
        """Bound worst regret, then reallocate exactly on the price witness."""
        if sum(a.calls for a in plan) > self.cap or not all(
                a in m for a, m in zip(plan, self.menus, strict=True)):
            raise ValueError("infeasible plan")
        values = [2 * self.burst * a.requested - inc
                  for a, inc in zip(plan, toll.increments_2, strict=True)]
        order = sorted((i for i, x in enumerate(values) if x > 0), key=lambda i: -values[i])
        shock = frozenset(order[:self.hot])
        cost = sum(a.cost for a in plan)
        upper = 2 * cost - toll.base_2 + sum(values[i] for i in shock)
        best, _ = self.optimum(shock)
        witness = cost + self.burst * sum(plan[i].requested for i in shock) - best
        return dict(lower=witness, upper=upper // 2, upper_2=upper, shock=sorted(shock))

    def minimize(self, increments):
        """Minimize nominal cost plus the largest positive scenario increments."""
        def risk(i, a):
            return max(0, 2 * self.burst * a.requested - increments[i])

        return _thresholds(self.menus, self.cap, self.hot, risk)


def _thresholds(menus, cap, hot, risk):
    """Exact top-k search. Each interval bound is one additive allocation."""
    grid = sorted({0} | {risk(i, a) for i, menu in enumerate(menus) for a in menu})
    chosen = None
    probes = bounds = 0

    def consider(plan):
        nonlocal chosen
        risks = [risk(i, a) for i, a in enumerate(plan)]
        score = 2 * sum(a.cost for a in plan) + _top(risks, hot)
        if chosen is None or score < chosen[0]:
            threshold = sorted(risks, reverse=True)[hot - 1] if hot else max(risks)
            chosen = score, threshold, plan, risks

    def inspect(price):
        nonlocal probes
        _, plan = allocate(menus, cap, lambda i, a: 2 * a.cost + max(0, risk(i, a) - price))
        consider(plan)
        probes += 1

    def bound(low, high):
        nonlocal bounds
        _, target, ref, risks = chosen
        t = min(high, max(low, target))
        base = hot * t + sum(2 * a.cost + max(0, x - t) for a, x in zip(ref, risks, strict=True))

        def difference(i, a):
            # The difference of two hinges is monotone in the threshold.
            d, e = risk(i, a), risks[i]
            end = high if d >= e else low
            return 2 * (a.cost - ref[i].cost) + max(0, d - end) - max(0, e - end)

        delta, plan = allocate(menus, cap, difference)
        consider(plan)
        bounds += 1
        return base + delta

    inspect(grid[-1])
    stack = [(0, len(grid) - 2)] if hot and len(grid) > 1 else []
    while stack:
        start, end = stack.pop()
        if end - start >= 2:
            lower = bound(grid[start], grid[end])
            if lower >= chosen[0]:
                continue
        mid = (start + end) // 2
        inspect(grid[mid])
        if start < mid:
            stack.append((start, mid - 1))
        if mid < end:
            stack.append((mid + 1, end))
    score, threshold, plan, _ = chosen
    return plan, dict(score_2=score, threshold_2=threshold, breakpoints=len(grid),
                      point_probes=probes, interval_bounds=bounds)
