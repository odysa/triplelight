"""Exact list plans from two run-length encoded degree histograms."""
from bisect import bisect_left, bisect_right
from dataclasses import dataclass
from itertools import accumulate, groupby
from operator import attrgetter
from typing import NamedTuple


def need(ok, reason):
    if not ok:
        raise ValueError(reason)


class Band(NamedTuple):
    """Equally priced vertices with a common degree and message."""
    degree: int
    message: int
    price: int
    count: int = 1


class Axis:
    """Sorted degrees with accumulated counts and prices."""

    def __init__(self, spec):
        entries = list(spec)
        for v in entries:
            need(isinstance(v, Band) and all(type(x) is int for x in v), "expected integral band")
            need(v.degree >= 0 and v.price >= 0 and v.count > 0, "invalid band")
        self.bands = sorted(entries, key=attrgetter("degree"), reverse=True)
        self._keys = [-v.degree for v in self.bands]
        self.starts = list(accumulate((v.count for v in self.bands), initial=0))
        self._price = list(accumulate((v.price * v.count for v in self.bands), initial=0))
        self._size = list(accumulate((v.degree * v.count for v in self.bands), initial=0))
        self.length = self.starts[-1]
        self.edges = self._size[-1]

    def before(self, threshold):
        """Number of vertices of strictly larger degree."""
        return self.starts[bisect_left(self._keys, -threshold)]

    def at(self, rank):
        need(0 <= rank < self.length, "invalid rank")
        return self.bands[bisect_right(self.starts, rank) - 1].degree

    def _prefix(self, rank, totals, unit):
        need(0 <= rank <= self.length, "invalid prefix")
        i = bisect_left(self.starts, rank)
        if self.starts[i] == rank:
            return totals[i]
        return totals[i-1] + (rank - self.starts[i-1]) * unit(self.bands[i-1])

    def mass(self, n):
        return self._prefix(n, self._size, attrgetter("degree"))

    def price(self, first, last):
        need(first <= last, "invalid interval")
        read = attrgetter("price")
        return self._prefix(last, self._price, read) - self._prefix(first, self._price, read)

    def classes(self, first, last):
        """Group removable list prices by their message."""
        output = []
        i = bisect_right(self.starts, first) - 1
        while self.starts[i] < last:
            band = self.bands[i]
            length = min(last, self.starts[i+1]) - max(first, self.starts[i])
            output.append((band.message, band.price * length))
            i += 1
        return [(v, sum(x[1] for x in members))
                for v, members in groupby(sorted(output), key=lambda x: x[0])]


@dataclass(frozen=True)
class Piece:
    start: int
    stop: int
    kind: str
    row: int
    col: int
    cost: int
    row_only: int
    col_only: int

    def probe(self, side, band):
        need(side in ("row", "col"), "axis")
        value = self.row if side == "row" else self.col
        if self.kind == side:
            return band.message != value
        if self.kind == "high":
            return band.degree < value
        if self.kind == "low":
            return band.degree > value
        return False


def _piece(rows, cols, start, stop, cuts):
    first = cols.before(stop - 1)
    last = cols.before(start)
    r = rows.classes(start, stop)
    c = cols.classes(first, last)
    need(len(r) > 0 and len(c) > 0, "empty variable block")

    def best(classes):
        saved, message = min((-p, v) for v, p in classes)
        return sum(p for _, p in classes) + saved, message

    x, a = best(r)
    y, b = best(c)
    if len(r) == 1:
        return Piece(start, stop, "row", a, 0, 0, 0, 0)
    if len(c) == 1:
        return Piece(start, stop, "col", 0, b, 0, 0, 0)

    choices = [(x, 0, a, 0), (y, 1, 0, b)]
    for k in cuts:
        if k >= start + 2:
            d = rows.at(k-1)
            row_cost = rows.price(min(stop, rows.before(d-1)), stop)
            col_cost = cols.price(cols.before(k-1), last)
            choices.append((row_cost + col_cost, 2, d, k))
        if k <= stop - 2:
            d = rows.at(k)
            row_cost = rows.price(start, max(start, rows.before(d)))
            col_cost = cols.price(first, cols.before(k))
            choices.append((row_cost + col_cost, 3, d, k))
    cost, choice, u, v = min(choices)
    return Piece(start, stop, ("row", "col", "high", "low")[choice],
                 u, v, cost, x, y)


def plan(row_bands, col_bands):
    """Minimum price with exact integer arithmetic and no vertex expansion.

    Rows are in stable nonincreasing degree order. All slot intervals
    are half-open and zero based. Thresholds refer to original degrees.
    """
    rows, cols = Axis(row_bands), Axis(col_bands)
    need(rows.edges == cols.edges, "different total edge counts")
    m = rows.length
    need(not rows.bands or rows.at(0) <= cols.length, "row too large")
    need(not cols.bands or cols.at(0) <= m, "column too large")

    # Slack is affine between the breakpoints of the two prefix sums.
    # Only unit cuts at a strict drop in row degrees can improve the plan.
    changes = rows.starts + [b.degree for b in cols.bands]
    tests = [v for v, _ in groupby(sorted(changes))]
    parts = []
    start = 0
    cuts = []
    variable = False
    for k in tests[1:]:
        degree_head = cols.before(k)
        slack = k * degree_head + cols.edges - cols.mass(degree_head) - rows.mass(k)
        need(slack >= 0, "infeasible margins")
        if slack:
            variable = True
            if slack == 1 and rows.at(k-1) > rows.at(k):
                cuts.append(k)
            continue

        if variable:
            parts.append(_piece(rows, cols, start, k, cuts))
            variable = False
            cuts = []
        else:
            if parts and parts[-1].kind == "forced":
                start = parts.pop().start
            parts.append(Piece(start, k, "forced", 0, 0, 0, 0, 0))
        start = k
    need(start == m, "unclosed schedule")
    return tuple(parts)
