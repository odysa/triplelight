"""A price-axis union of rectangles for the temporal prefix relaxation."""
from collections import defaultdict

from ..oracle.cut import _Flow
from .temporal import fixed_cost


def _strips(intervals):
    """Yield elementary price strips and their contiguous active occurrences."""
    n = len(intervals)
    i = j = 0
    at = intervals[0][0]
    while j < n:
        while i < n and intervals[i][0] == at:
            i += 1
        while j < i and intervals[j][1] == at:
            j += 1
        if i == j:
            if i < n:
                at = intervals[i][0]
            continue
        end = intervals[j][1]
        stop = min(end, intervals[i][0]) if i < n else end
        yield stop - at, j, i
        at = stop


class _Network:
    def __init__(self, infinity):
        self.net = _Flow()
        self.source = self.net.node()
        self.sink = self.net.node()
        self._inf = infinity
        self._requests = defaultdict(list)
        self._copies = []

    def _variable(self, side, levels):
        chain = {}
        previous = None
        for level in levels:
            vertex = chain[level] = self.net.node()
            if previous is not None:
                self._imply(side, vertex, previous)
            previous = vertex
        return chain

    def _imply(self, side, high, low):
        if side:
            self.net.arc(high, low, self._inf)
        else:
            self.net.arc(low, high, self._inf)

    def add(self, start, end, pair, options):
        copies = []
        for side, root in enumerate(pair):
            levels = sorted({choice[side] for choice in options if choice[side]})
            chain = self._variable(side, levels)
            if chain:
                self._requests[side, root].append((start, end, chain))
            copies.append(chain)
        self._copies.append(copies)
        left, right = copies
        if options[0][0]:
            self.net.arc(left[options[0][0]], self.sink, self._inf)
        if options[-1][1]:
            self.net.arc(self.source, right[options[-1][1]], self._inf)
        for (_, y), (x, _) in zip(options, options[1:]):
            self.net.arc(left[x], right[y], self._inf)

    def _bill(self, side, stripe, width):
        old = 0
        for level, vertex in stripe.items():
            cost = width * (level - old)
            if side:
                self.net.arc(vertex, self.sink, cost)
            else:
                self.net.arc(self.source, vertex, cost)
            old = level

    def link(self):
        for (side, _), intervals in self._requests.items():
            for width, start, end in _strips(intervals):
                if end == start + 1:
                    self._bill(side, intervals[start][2], width)
                    continue
                active = intervals[start:end]
                levels = sorted({level for _, _, chain in active for level in chain})
                strip = self._variable(side, levels)
                self._bill(side, strip, width)
                for _, _, chain in active:
                    for level, vertex in chain.items():
                        self._imply(side, vertex, strip[level])
        self._requests.clear()

    def extract(self, rows, options, solver):
        if solver:
            value, shore = solver(self.net, self.source, self.sink)
        else:
            value, shore = self.net.cut(self.source, self.sink)
        if value >= self._inf:
            raise ArithmeticError("a mandatory envelope edge was cut")
        answers = []
        for (s, t), (left, right), choices in zip(rows, self._copies, options):
            x = max((k for k, v in left.items() if not shore[v]), default=0)
            y = max((k for k, v in right.items() if shore[v]), default=0)
            _, a, b = min((a + b, a, b) for a, b in choices if a <= x and b <= y)
            answers.append({(0, s): a, (1, t): b})
        return value, answers


def solve(rows, options, capacity, prices, unit, solver=None):
    """Same price bound as temporal.solve, with O(unit × input size) arcs."""
    if len(prices) != len(rows) or type(unit) is not int or unit <= 0:
        raise ValueError("invalid denominator or vector length")
    if any(type(fee) is not int or not 0 <= fee <= unit for fee in prices):
        raise ValueError("invalid integral price vector")
    infinity = (unit * len(rows) + sum(prices)) * capacity + 1
    if infinity >= 1 << 64:
        raise OverflowError("envelope capacity exceeds u64")
    network = _Network(infinity)
    at = 0
    for pair, choices, price in zip(rows, options, prices, strict=True):
        network.add(at, at + unit + price, pair, choices)
        at += price
    network.link()
    value, bundles = network.extract(rows, options, solver)
    if fixed_cost(bundles, prices, unit) != value:
        raise ArithmeticError("area does not equal the priced calendar")
    return value - capacity * at, bundles
