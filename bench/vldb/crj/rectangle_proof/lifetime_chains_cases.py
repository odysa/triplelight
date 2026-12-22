"""Sparse ordered supports witnessing both information bounds at every width."""
from collections import Counter
from itertools import product
import json

from .lifetime_chains import Chains, Object, partners
from .lifetime_chains_checks import _cases, _literal, _need, _paths


def _blocks(k, hidden, unit, extra):
    """A collector and a distributor serialize blocks without ordering their lanes."""
    cells, tickets, route, jobs = [], [], [], []
    width = 4*k+1
    for block, h in enumerate(hidden):
        row = block*(k+1)
        base = block*width
        second = (row+h, base+2*k+2*h+1)
        lanes = []
        for i in range(k):
            prefix = [(row+i, base+i)] if block else []
            c = base+2*k+2*i
            first, last = (row+i, c), (row+i, c+1)
            lanes.append(prefix+[first, last])
            tickets.append((unit, first, second))
            if i != h and extra:
                tickets.append((extra, last, second))
            cells.extend(lanes[-1])
            if block+1 < len(hidden):
                cells.append((row+i, base+4*k))

        def block_order(indices):
            return [cell for j in indices for cell in lanes[j]]

        route.extend(block_order([h]+[j for j in range(k) if j != h]))
        jobs.extend(block_order([j for j in range(k) if j != h]+[h]))
        if block+1 < len(hidden):
            gather = [(row+j, base+4*k) for j in range(k)]
            gate = [(row+k, base+4*k)]+[(row+k, base+width+j) for j in range(k)]
            route.extend(gather+gate)
            jobs.extend(gather+gate)
            cells.extend(gate)
    prev, ends = partners(cells)
    labels = {cell: i for i, cell in enumerate(cells)}
    parts = [[] for _ in range(k)]
    for e in sorted(set(ends.values())):
        i = min(k-1, cells[e][0] % (k+1))
        parts[i].append(e)
    d = Chains(prev, parts)
    objs = [Object(w, 0, (labels[p],), tuple(sorted({labels[p], labels[q]})))
            for w, p, q in tickets]
    for t in objs:
        d.owners(t)
    for path, expected in ((route, unit), (jobs, k*unit+(k-1)*extra)):
        order = tuple(map(labels.__getitem__, path))
        at = {v: i for i, v in enumerate(order)}
        _need(len(at) == len(order) == len(cells), "missing request")
        _need(all(at[u] < at[v] for v, incoming in enumerate(prev) for u in incoming),
              "partner order")
        _need(_literal(order, objs) == expected, "block price")
    return prev, d, objs


def _sharp():
    stats = Counter()
    for k in range(1, 5):
        for extra in range(5):
            cases = [_blocks(k, (h,), 4, extra) for h in range(k)]
            for p in _paths(cases[0][0]):
                # Transcript always pays 4 at both choices' first event,
                # reports no refunds, and quotes 0 throughout the second events.
                h = max(range(k), key=lambda j: p.index(2*j+1))
                instances = cases[h][-1]
                prices = {t.triggers[0]: t.size for t in instances}
                _need(all(prices.get(e, 0) == (4 if e % 2 == 0 else extra)
                          for e in p[:-1]), "different pre-disclosure purchase")
                _need(all(p[-1] in t.owners for t in instances), "early refund")
                _need(_literal(p, instances) == 4*k+(k-1)*extra, "not sharp")
                stats["orders"] += 1
            stats["shapes"] += 1
        for hidden in product(range(k), repeat=3):
            for extra in (0, 2, 4):
                _blocks(k, hidden, 4, extra)
                stats["chained"] += 1
    for k in (8, 16, 64):
        _blocks(k, (k-1, k//2, 0), 4, 4)
        stats["large"] += 1
    return stats


def _meter(d, objects, priced):
    starts = [[] for _ in range(d.count)]
    ends = [[] for _ in starts]
    left, labels = [], []
    for i, t in enumerate(objects):
        left.append(len(t.owners))
        labels.append(-1)
        for u in t.triggers:
            starts[u].append(i)
        for u in t.owners:
            ends[u].append(i)
    stats = Counter()
    order = []

    def quote(e, side):
        stats["quotes"] += 1
        stats["quoted_triggers"] += len(starts[e])
        return sum(objects[i].size for i in starts[e] if labels[i] < 0)

    def commit(e, side):
        order.append(e)
        price = 0
        for i in starts[e]:
            if labels[i] < 0:
                price += objects[i].size
                labels[i] = side
        refunds = []
        for i in ends[e]:
            left[i] -= 1
            if not left[i]:
                t = objects[i]
                refunds.append((labels[i], t.size-t.keep))
        return price, refunds

    stats["price"] = d.online(commit, quote if priced else None)
    _need(_literal(order, objects) == stats["price"], "metered replay")
    return dict(stats)


def _identity(n, sparse):
    cells = []
    for i in range(n):
        if i == n-1 or not sparse:
            cells.extend((i, j) for j in range(n) if j != i)
        else:
            cells.extend((i, j) for j in sorted({(i-1) % n, (i+1) % n, n-1}))
    graph, ends = partners(cells)
    parts = [tuple(ends[a, j] for j in range(n-1)) for a in (0, 1)]
    d = Chains(graph, parts)
    labels = {c: i for i, c in enumerate(cells)}
    objects, first = [], {}
    for e, (i, j) in enumerate(cells):
        first.setdefault((0, i), e)
        first.setdefault((1, j), e)
    for i in range(n):
        for a in (0, 1):
            objects.append(Object(2192, 0, (first[a, i],), (ends[a, i],)))
        j = (i+1) % n
        owners = tuple(sorted({ends[0, i], ends[1, j]}))
        objects.append(Object(5440, 0, (labels[i, j],), owners))
    oracle = d.two(objects)
    optimum = oracle.exact()
    order = list(d.expand(oracle.word(optimum)))
    _need(_literal(order, objects) == optimum, "identity optimum")
    pos = {u: j for j, u in enumerate(order)}
    _need(all(pos[v] < pos[u] for u, prev in enumerate(graph) for v in prev),
          "identity predecessor")
    blind = _meter(d, objects, False)
    priced = _meter(d, objects, True)
    _need(optimum <= blind["price"] <= 3*optimum, "blind identity")
    _need(optimum <= priced["price"] <= 2*optimum, "quoted identity")
    return dict(n=n, sparse=sparse, events=len(cells), queue_items=sum(map(len, d.queues)),
                objects=len(objects), owners=sum(len(t.owners) for t in objects),
                optimum=optimum, blind=blind, priced=priced)


if __name__ == "__main__":
    controls = [_identity(n, sparse) for n, sparse in
                ((4, False), (8, False), (32, False), (32, True), (8192, True))]
    print(json.dumps(dict(**_cases(), lower=_sharp(), identity=controls), indent=2))
