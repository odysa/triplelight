"""Lower bounds for ordered meeting prefixes from the delivered evidence alone."""
from collections import Counter, deque
from dataclasses import dataclass

from .walks import term


UNIT = 1 << 64


class _Cut:
    """Rebuild the BFS layers before the last event, without reading any graph."""
    def __init__(self, root, events):
        self.root = term(root)
        self.position = {root: 0}
        depth = {root: 0}
        queue = deque([root])
        self.arrived = {}
        self.paid = 0
        frontier = 0
        for self.paid, v in enumerate(events, 1):
            if not queue:
                raise ValueError("event after exhaustion")
            frontier = depth[queue[0]]
            if v is None:
                queue.popleft()
            else:
                self.arrived.setdefault(term(v), self.paid)
                if v not in depth:
                    depth[v] = frontier + 1
                    self.position[v] = self.paid
                    queue.append(v)
        self.pending = len(queue)
        self.bands = [[] for _ in range(frontier + 1)]
        for v, age in self.position.items():
            if age < self.paid:
                self.bands[min(depth[v], frontier)].append(v)


class _Axis:
    def __init__(self, streams):
        self.roles = {s: _Cut(s, events) for s, events in streams.items()}
        self.all = Counter()
        self.arrived = Counter()
        self.closed = Counter()
        self.count = Counter()
        self.demand = Counter()
        self.terminal = 0
        for c in self.roles.values():
            self.all.update(c.position.keys())
            self.arrived.update(c.arrived.keys())
            if not c.pending:
                self.terminal += 1
                self.closed.update(c.arrived.keys())
            for layer in c.bands:
                for v in layer:
                    self.count[v] += 1
                    self.demand[v] += c.paid - c.position[v]

    def refunds(self, opposite, reserve):
        # An exhausted debtor omitted by a column must be certified by
        # that column's own exhaustion. Only future list ends pay this.
        refunds = {}
        for t, c in opposite.roles.items():
            missing = self.terminal - self.closed[t]
            if missing and c.pending:
                refunds[t] = (UNIT * (c.pending - reserve) // missing
                              + reserve * (UNIT // len(self.roles)))
        return refunds

    def _quote(self, c, opposite, negative, proportional):
        remaining = max(opposite.arrived[c.root],
                        sum(v in opposite.roles for v in c.arrived),
                        max((opposite.all[v] for v in c.arrived), default=0))
        prior = UNIT
        paid = c.paid * UNIT
        single = paid
        bands = []
        for layer in c.bands:
            full = max(0, remaining - sum(opposite.all[v] for v in layer))
            prices = [(UNIT * (c.paid - c.position[v]) // self.demand[v]
                       if proportional else UNIT // self.count[v]) for v in layer]
            grade = min(prices)
            local = paid
            for v, share in zip(layer, prices, strict=True):
                remaining = max(0, remaining - opposite.all[v])
                prior = min(prior, share)
                value = UNIT * c.position[v] + remaining * prior
                single = min(single, value + negative[0])
                local = min(local, value + full * max(0, grade - prior))
            bands.append((local, full, full * grade))
        layers = ends = split = paid
        future = adjacent = first_end = 0
        for local, full, price in reversed(bands):
            layers = min(layers, local + negative[0] + future)
            # At distance >= 2 above the cut there is also a distinct
            # end event for the newly discovered origin. Optionally
            # split the first old list end across all opposite debtors.
            deeper = 2 * future - adjacent
            ends = min(ends, local + negative[0] + deeper)
            split = min(split, local + negative[1] + deeper + first_end)
            future += price
            adjacent, first_end = price, full * (UNIT // len(self.roles))
        return single, layers, ends, split

    def charges(self, opposite):
        refunds = [self.refunds(opposite, reserve) for reserve in (0, 1)]
        available = [sum(r.values()) for r in refunds]
        totals = [Counter() for _ in range(8)]
        for c in self.roles.values():
            if not c.paid:
                continue
            negative = [0, 0]
            if not c.pending:
                for i, cap in enumerate(refunds):
                    negative[i] = available[i] - sum(cap.get(v, 0) for v in c.arrived)
            for j in (0, 1):
                for level, price in enumerate(self._quote(c, opposite, negative, j)):
                    totals[2 * level + j][c.root] = price
        return totals

    def residue(self, prices):
        total = 0
        visible, seed = Counter(), Counter()
        for s, c in self.roles.items():
            end, start = c.paid * UNIT, prices[s]
            total += end - start
            for v, age in c.position.items():
                visible[v] += end - max(start, age * UNIT)
            seed[s] = max(0, UNIT * c.arrived.get(s, c.paid) - start)
        return total, visible, seed

    def eligible(self, prices, opposite):
        # Count safe mass on the complete bipartite residual token graph,
        # subtracting a union bound on earlier shared marks at each cut.
        total, visible, seed = opposite
        area = 0
        for s, c in self.roles.items():
            start = prices[s]
            excluded = visible[s] - seed[s]
            for v, age in c.arrived.items():
                stop = max(start, age * UNIT)
                area += (stop - start) * max(0, total - excluded)
                start = stop
                excluded += seed[s] if v == s else visible[v]
            area += (c.paid * UNIT - start) * max(0, total - excluded)
        return area


def _ceil(value, unit=UNIT):
    return (value + unit - 1) // unit


def _pack(left, right, x, y):
    f, r = left.residue(x), right.residue(y)
    width = max(f[0], r[0], 1)
    eligible = max(left.eligible(x, r), right.eligible(y, f))
    return _ceil((sum(x.values()) + sum(y.values())) * width + eligible, UNIT * width)


@dataclass(frozen=True)
class Price:
    paid: int
    single: int
    layers: int
    ends: int
    equal: int
    proportional: int
    packing_only: int
    combined: int


def certify(left, right):
    """Positive-length products. Values are iterables of neighbor IDs or None for ends."""
    a, b = _Axis(left), _Axis(right)
    x, y = a.charges(b), b.charges(a)
    p, q = [[_ceil(sum(arm.values())) for arm in side] for side in (x, y)]
    equal = max(p[::2]) + max(q[::2])
    proportional = max(p[1::2]) + max(q[1::2])
    single = max(p[:2]) + max(q[:2])
    layers = max(p[2:4]) + max(q[2:4])
    ends = max(p) + max(q)
    bare = _pack(a, b, Counter(), Counter())
    best = [max(arms[2:], key=lambda arm: sum(arm.values())) for arms in (x, y)]
    combined = max(ends, bare, _pack(a, b, *best))
    return Price(sum(c.paid for axis in (a, b) for c in axis.roles.values()),
                 single, layers, ends, equal, proportional, bare, combined)
