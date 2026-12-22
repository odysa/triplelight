"""Independent min-max path checks on explicit physical edges with complete retained frames."""
from pressure import require


def candidates(axis, window, cap, limit):
    i, a, b, j = window
    edges = {}
    for first in range(i, j):
        temp = 0
        labels = set()
        out = []
        for p in range(first, j):
            if axis[p+1] - axis[first] > cap:
                break
            if p < a or p >= b:
                temp += axis[p+1] - axis[p]
            labels.add(0 if p < a else 2 if p >= b else 1)
            out.append((p+1, temp, len(labels) if len(labels) > 1 else 0))
        edges[first] = out
    # At exact submission count keep the smallest reusable temporary
    # for each endpoint, cumulative descriptors and simultaneous table.
    states = {(i, 0, 0): 0}
    for n in range(1, limit + 1):
        new = {}
        for (first, total, live), old in states.items():
            for after, amount, views in edges.get(first, ()):
                key = after, total + views, max(live, 16 * views)
                new[key] = min(new.get(key, cap + 1), max(amount, old))
        states = new
        for (after, total, live), amount in states.items():
            if after == j:
                yield (amount+live, total, n, live, amount)


def verify(source, plan, choices, limit, maximum):
    best = min(p for p in choices if p[2] <= limit and p[1] <= maximum)
    require(plan[:5] == best, "one-buffer frontier disagreement")
    i, a, b, j = source.window
    temporary = table = d = n = 0
    at = i
    for first, last in source.groups(plan):
        require(first == at < last <= j and source.axis[last] - source.axis[first] <= source.cap,
                "invalid group")
        amount = sum(source.axis[p+1]-source.axis[p] for p in range(first,last)
                     if p < a or p >= b)
        pieces = 1 + sum(first < edge < last for edge in (a, b))
        if pieces > 1:
            d += pieces
            table = max(table, 16 * pieces)
        temporary = max(temporary, amount)
        at = last
        n += 1
    require(at == j and (d, n, table, temporary) == plan[1:5], "unattained plan")


def missing(axis, demand, held, cap):
    """Contiguous missing-run path. A cached frame advances at no submission cost."""
    i, j = demand
    a, b = held
    prices = {i: (0, 0)}
    for first in range(i, j):
        old, peak = prices[first]
        if a <= first < b:
            prices[first+1] = old, peak
            continue
        for p in range(first, j):
            size = axis[p+1] - axis[first]
            if size > cap or a <= p < b:
                break
            new = (old+1, max(peak, size))
            prices[p+1] = min(new, prices.get(p+1, (j+1, cap)))
    return prices[j]
