#!/usr/bin/env python3
"""Check every top-k threshold independently by dual envelopes and a capacity DP."""
from collections import Counter
import json

from pos_regret_study import DATA, read_menus, require


def marginal(menus, threshold, cap):
    """One shadow price for this threshold. The audit doubles cost again."""
    slopes = []
    for menu in menus:
        levels = [None] * 3
        for base, risk, calls in menu:
            value = base + max(0, risk - threshold)
            for k in range(calls, 3):
                if levels[k] is None or value < levels[k]:
                    levels[k] = value
        first, second = levels[0] - levels[1], levels[1] - levels[2]
        slopes.extend((2 * first, 2 * second) if first >= second else (first + second,) * 2)
    if cap == len(slopes):
        return 0
    return sorted(slopes, reverse=True)[max(0, cap - 1)]


def sweep(menus, cap, hot, price, pending):
    """Lower bounds on twice the objective at all pending thresholds.

    Each priced action is max(floor, intercept - u), where u = 2 * threshold.
    At increasing intercepts only strictly decreasing floors can be relevant.
    Each surviving line descends from the preceding floor to its own.
    """
    changes = Counter()
    value = -cap * price
    for menu in menus:
        options = [(2 * (base + d) + price * c, 2 * base + price * c) for base, d, c in menu]
        options.sort()
        previous = options[0][0]
        value += previous
        for intercept, floor in options:
            if floor < previous:
                changes[intercept - previous] -= 1
                changes[intercept - floor] += 1
                previous = floor
    events = iter(sorted(changes.items()))
    event = next(events, None)
    at, slope = 0, hot
    for threshold in pending:
        u = 2 * threshold
        while event is not None and event[0] <= u:
            point, step = event
            value += slope * (point - at)
            at = point
            slope += step
            event = next(events, None)
        yield threshold, value + slope * (u - at)


def capacity_dp(menus, threshold, cap, hot):
    """Slow and integral. Enumerate all capacities, no price or sorted gains."""
    last = [0] * (cap + 1)
    for menu in menus:
        levels = [None] * 3
        for base, d, c in menu:
            val = base + max(0, d - threshold)
            if levels[c] is None or val < levels[c]:
                levels[c] = val
        row = [v + levels[0] for v in last]
        for c in (1, 2):
            if levels[c] is not None:
                extra = levels[c]
                for k in range(c, cap + 1):
                    alternative = last[k - c] + extra
                    if alternative < row[k]:
                        row[k] = alternative
        last = row
    return last[-1] + hot * threshold


def certify(menus, cap, hot, target, pivot):
    """Prove that no grid point improves an already feasible score."""
    pending = sorted({0} | {d for menu in menus for _, d, _ in menu})
    require(pivot in pending, "unknown incumbent threshold")
    prices, exact = [], []
    while pending:
        price = marginal(menus, pivot, cap)
        if price not in prices:
            prices.append(price)
            pending = [t for t, lower in sweep(menus, cap, hot, price, pending)
                       if (lower + 1) // 2 < target]
        if pivot in pending:
            require(capacity_dp(menus, pivot, cap, hot) >= target, "suboptimal threshold plan")
            exact.append(pivot)
            pending.remove(pivot)
        if pending:
            pivot = pending[len(pending) // 2]
    return dict(prices=prices, integral_checks=exact)


def reprice(menus, price, burst, method):
    def offset(menu):
        if method == "absolute":
            return 0
        if method == "excess":
            return 2 * burst * menu[0].requested
        charge = 0 if method == "free" else price

        def minimum(visits):
            return min(2 * (a.stored + visits * a.requested) + charge * a.calls for a in menu)

        return minimum(1 + burst) - minimum(1)

    frames = []
    for menu in menus:
        d = offset(menu)
        frames.append([(2 * (a.stored + a.requested), max(0, 2 * burst * a.requested - d), a.calls)
                       for a in menu])
    return frames


def optimize(menus, costs, cap, hot):
    """Solve without the incumbent or thresholds selected by the other solver.

    A bound stays valid under any later price. At each step, optimize the
    most promising unresolved threshold exactly and keep the stronger bounds.
    """
    from pos_regret import allocate

    pending = dict.fromkeys(sorted({0} | {d for row in costs for _, d, _ in row}), 0)
    price = marginal(costs, max(pending), cap)
    prices, probes = [], []
    best = answer = None
    risks = [{a: d for a, (_, d, _) in zip(menu, row, strict=True)}
             for menu, row in zip(menus, costs, strict=True)]
    while pending:
        if price not in prices:
            prices.append(price)
            for t, lb in sweep(costs, cap, hot, price, pending):
                pending[t] = max(pending[t], (lb + 1) // 2)
        t = min(pending, key=pending.get)
        if best is not None and pending[t] >= best:
            break
        probes.append(t)
        del pending[t]
        _, plan = allocate(menus, cap, lambda i, a: 2 * a.cost + max(0, risks[i][a] - t))
        exposure = sorted((risks[i][a] for i, a in enumerate(plan)), reverse=True)
        value = 2 * sum(a.cost for a in plan) + sum(exposure[:hot])
        if best is None or value < best:
            best, answer = value, plan
        price = marginal(costs, t, cap)
    return answer, dict(score_2=best, prices=prices, thresholds=probes)


def audit():
    data = read_menus()
    cases = json.loads((DATA / "summary.json").read_bytes())["cases"]
    results = []
    for row in cases:
        frames = data[tuple(row["panel"].split("-"))]
        menus = [frames[i] for i in sorted(frames)]
        result = {key: row[key] for key in ("panel", "cap", "hot")}
        for method in ("absolute", "excess", "free", "priced"):
            target = row["policies"][method]["search"]
            costs = reprice(menus, row["price_2"], row["burst"], method)
            check = certify(costs, row["cap"], row["hot"], target["score_2"], target["threshold_2"])
            plan, search = optimize(menus, costs, row["cap"], row["hot"])
            require(search["score_2"] == target["score_2"], "solver disagreement")
            result[method] = dict(check=check, search=search, stored=sum(a.stored for a in plan),
                                  requested=sum(a.requested for a in plan), calls=sum(a.calls for a in plan))
        results.append(result)
    return results


if __name__ == "__main__":
    print(json.dumps(audit(), indent=2))
