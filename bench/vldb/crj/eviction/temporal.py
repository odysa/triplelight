"""One weighted cut for ordered prefix obligations with memory prices."""
from collections import defaultdict

from ..oracle.cut import _Flow


def _prefix_sum(prices):
    totals = [0]
    for fee in prices:
        totals.append(totals[-1] + fee)
    return totals


def fixed_cost(bundles, prices, unit):
    """For one witness calendar, keep a gap iff it costs at most a load.

    More frequent levels of a given role can never have a more expensive
    gap than a less frequent level covering that time. Work with ranges of
    equal next-use times and retain the prefix order on ties.
    """
    totals = _prefix_sum(prices)
    past = defaultdict(list)
    cost = 0
    for i, need in enumerate(bundles):
        for role, size in need.items():
            if not size:
                continue
            cost += (unit + prices[i]) * size
            seen = past[role]
            old = 0
            while seen and seen[-1][0] <= size:
                level, at = seen.pop()
                saving = max(0, unit - (totals[i] - totals[at + 1]))
                cost -= (level - old) * saving
                old = level
            if seen:
                saving = max(0, unit - (totals[i] - totals[seen[-1][1] + 1]))
                cost -= (size - old) * saving
            seen.append((size, i))
    return cost


def _chain(net, source, sink, infinity, side, levels, previous, load, fee, saved):
    chain = {}
    last = 0
    for level in levels:
        token = chain[level] = net.node()
        width = level - last
        price = (load + fee) * width
        if not side:
            if price:
                net.arc(source, token, price)
            if last:
                net.arc(chain[last], token, infinity)
            if saved:
                net.arc(previous[level], token, saved * width)
        else:
            if price:
                net.arc(token, sink, price)
            if last:
                net.arc(token, chain[last], infinity)
            if saved:
                net.arc(token, previous[level], saved * width)
        last = level
    return chain


def solve(rows, options, capacity, prices, unit, solver=None):
    """Minimize load plus holding charges. Enforce per-row feasibility."""
    if len(prices) != len(rows) or unit <= 0 or any(p < 0 or p > unit for p in prices):
        raise ValueError("invalid memory price vector")
    # Independent witnesses are feasible and use at most capacity per row.
    infinity = (unit * len(rows) + sum(prices)) * capacity + 1
    if infinity >= 1 << 64:
        raise OverflowError("temporal cut capacity exceeds u64")
    net = _Flow()
    source, sink = net.node(), net.node()
    totals = _prefix_sum(prices)
    marks = defaultdict(set)
    for (s, t), choices in zip(rows, options, strict=True):
        for x, y in choices:
            if x:
                marks[0, s].add(x)
            if y:
                marks[1, t].add(y)
    levels = {key: sorted(values) for key, values in marks.items()}

    previous = {}
    copies = []
    for i, (pair, choices) in enumerate(zip(rows, options)):
        sides = []
        for side, root in enumerate(pair):
            role = side, root
            before, old = previous.get(role, (None, None))
            saved = 0 if old is None else max(0, unit - (totals[i] - totals[before + 1]))
            chain = _chain(net, source, sink, infinity, side, levels.get(role, ()), old,
                           unit - saved, prices[i], saved)
            previous[role] = i, chain
            sides.append(chain)
        left, right = sides
        copies.append(sides)
        # Clipping choices by capacity can force a strictly positive
        # minimum on one or both sides. Preserve these unary constraints.
        if choices[0][0]:
            net.arc(left[choices[0][0]], sink, infinity)
        if choices[-1][1]:
            net.arc(source, right[choices[-1][1]], infinity)
        for (_, b), (a, _) in zip(choices, choices[1:]):
            net.arc(left[a], right[b], infinity)

    value, side = solver(net, source, sink) if solver else net.cut(source, sink)
    if value >= infinity:
        raise ArithmeticError("a temporal cut crossed a mandatory arc")
    bundles = []
    for (s, t), (left, right), choices in zip(rows, copies, options):
        x = max((k for k, v in left.items() if not side[v]), default=0)
        y = max((k for k, v in right.items() if side[v]), default=0)
        _, a, b = min((a + b, a, b) for a, b in choices if a <= x and b <= y)
        bundles.append({(0, s): a, (1, t): b})
    if fixed_cost(bundles, prices, unit) != value:
        raise ArithmeticError("projected witness calendar differs from the minimum cut")
    return value - capacity * sum(prices), bundles
