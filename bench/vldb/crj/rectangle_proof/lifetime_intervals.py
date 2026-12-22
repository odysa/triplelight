"""Weighted directed intervals for sparse retained-price schedules."""
from collections import Counter


def _members(bits):
    while bits:
        bit = bits & -bits
        bits ^= bit
        yield bit.bit_length()-1


def _finish(outgoing):
    seen = 0
    order = []
    for v in range(len(outgoing)):
        if seen >> v & 1:
            continue
        stack = [(v, outgoing[v])]
        seen |= 1 << v
        while stack:
            u, remaining = stack.pop()
            todo = remaining & ~seen
            if todo:
                bit = todo & -todo
                w = bit.bit_length()-1
                stack.extend(((u, todo ^ bit), (w, outgoing[w])))
                seen |= bit
            else:
                order.append(u)
    return order


def _parts(incoming, outgoing):
    left = (1 << len(incoming))-1
    for x in reversed(_finish(outgoing)):
        if not left >> x & 1:
            continue
        todo = 1 << x
        group = []
        while todo:
            bit = todo & -todo
            left ^= bit
            y = bit.bit_length()-1
            group.append(y)
            todo = (todo | incoming[y]) & left
        yield group


def _component(group, outgoing, amounts, stats):
    """First-introduction layouts, charging the next vertex before any drop."""
    n = len(group)
    stats["parts"] += 1
    stats["largest"] = max(stats["largest"], n)
    stats["states"] += 1 << n
    if n == 1:
        return amounts[group[0]], group
    edges = [sum(1 << j for j, y in enumerate(group) if outgoing[x] >> y & 1)
             for x in group]
    bound = 1 << n
    full = bound-1
    targeted = [0]*bound
    weight = [0]*bound
    for mask in range(1, bound):
        bit = mask & -mask
        k = bit.bit_length()-1
        targeted[mask] = targeted[mask ^ bit] | edges[k]
        weight[mask] = weight[mask ^ bit]+amounts[group[k]]
    prices, choose = [0]*bound, [None]*bound
    for mask in reversed(range(full)):
        unseen = full ^ mask
        open_cost = weight[mask & targeted[unseen]]
        prices[mask], choose[mask] = min(
            (max(open_cost+amounts[group[i]], prices[mask | (1 << i)]), i)
            for i in _members(unseen))
    order = []
    seen = 0
    while seen != full:
        i = choose[seen]
        seen |= 1 << i
        order.append(group[i])
    return prices[0], order


def layout(incoming, amounts, *, stats=None):
    """Input masks index in-neighbors. The price includes the current introduction."""
    if stats is None:
        stats = Counter()
    outgoing = [0]*len(incoming)
    for y, mask in enumerate(incoming):
        for x in _members(mask):
            outgoing[x] |= 1 << y
    peak, order = 0, []
    for component in _parts(incoming, outgoing):
        value, steps = _component(component, outgoing, amounts, stats)
        peak = max(peak, value)
        order.extend(steps)
    return peak, order


class Intervals:
    """One vertex per distinct positive purchase and refund pair."""
    def __init__(self, profile):
        permanent = [list(side) for side in profile.rest]
        amounts = []
        due = []
        self.cells = list(profile.support.positions())
        self.bought = []
        axes = profile.support.rows, profile.support.cols
        for cell in self.cells:
            start = len(amounts)
            group = Counter()
            for i, endpoint in enumerate(cell):
                bought = profile.steps[cell][i]
                keep = min(permanent[i][endpoint], bought)
                permanent[i][endpoint] -= keep
                last = axes[i][endpoint][-1]
                terminal = (last, endpoint) if i else (endpoint, last)
                group[terminal] += bought-keep
                group[None] += keep
            for target, units in group.items():
                if units:
                    amounts.append(units)
                    due.append(target)
            self.bought.append(range(start, len(amounts)))
        self.amounts = amounts
        ancestors = dict.fromkeys(due)
        ancestors[None] = (1 << len(amounts))-1
        previous = {}
        for cell, groups in zip(self.cells, self.bought):
            seen = sum(1 << i for i in groups)
            for owner in enumerate(cell):
                seen |= previous.get(owner, 0)
            for owner in enumerate(cell):
                previous[owner] = seen
            if cell in ancestors:
                ancestors[cell] = seen
        self.incoming = [ancestors[e] ^ (1 << i) for i, e in enumerate(due)]

    def schedule(self, order):
        """Earliest common bag per demand, retaining input order on ties."""
        index = {x: i for i, x in enumerate(order)}
        buckets = [[] for _ in range(len(order)+1)]
        previous = {}
        for cell, groups in zip(self.cells, self.bought):
            slot = max((index[x]+1 for x in groups), default=0)
            for owner in enumerate(cell):
                slot = max(slot, previous.get(owner, 0))
            for owner in enumerate(cell):
                previous[owner] = slot
            buckets[slot].append(cell)
        return [cell for bucket in buckets for cell in bucket]

    def solve(self, *, stats=None):
        peak, order = layout(self.incoming, self.amounts, stats=stats)
        return peak, self.schedule(order)
