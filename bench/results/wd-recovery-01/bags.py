"""Independent whole-bag equality for sparse co-occurrence of blank labels.

Each row has fixed column order. None means unbound, bytes represent an exact
named cell and an integer is a blank handle local to this answer. Never use
a cell hash as a substitute for equality. No files or network are required.
"""
from collections import Counter, defaultdict
from itertools import permutations
from math import factorial


class Limit(Exception):
    """Inconclusive. A bound must never imply agreement or disagreement."""


def integer(n):
    return n.to_bytes(8, "big")


def field(data):
    return integer(len(data)) + data


def packed(row, rename):
    def cell(x):
        if x is None:
            return b"U"
        if type(x) is bytes:
            return b"T" + field(x)
        if type(x) is int:
            return b"B" + integer(rename[x])
        raise ValueError("cell type")
    return b"".join(map(cell, row))


class Bag:
    def __init__(self, columns):
        self.columns = tuple(columns)
        if (not 0 < len(self.columns) <= 32 or len(set(self.columns)) != len(self.columns)
                or not all(type(c) is bytes and c for c in self.columns)):
            raise ValueError("projection")
        self.ground = Counter()
        self.active = Counter()
        self.labels = set()
        self.rows = self.coupled = 0

    def add(self, row):
        row = tuple(row)
        if len(row) != len(self.columns):
            raise ValueError("width")
        if self.rows >= 100_000:
            raise Limit
        if any(type(x) not in (int, bytes) and x is not None for x in row):
            raise ValueError("cell")
        self.rows += 1
        labels = {x for x in row if type(x) is int}
        if labels:
            self.active[row] += 1
            self.labels.update(labels)
            self.coupled += int(len(labels) > 1)
        else:
            self.ground[packed(row, {})] += 1

    def stats(self):
        return dict(rows=self.rows, affected_rows=sum(self.active.values()),
                    coupled_rows=self.coupled, labels=len(self.labels))

    def order(self):
        # Only rows with several distinct blanks constrain a permutation
        # between labels. Their multiplicities stay in the exact multiset.
        pivots = [row for row in self.active if len({x for x in row if type(x) is int}) > 1]
        if len(pivots) > 6:
            raise Limit
        linked = {x for row in pivots for x in row if type(x) is int}
        singles = defaultdict(list)
        connected = []
        for row, count in self.active.items():
            v = next(x for x in row if type(x) is int)
            if v in linked:
                connected.append((row, count))
            else:
                singles[v].append((packed(row, {v: 0}), count))
        if factorial(len(pivots)) * len(connected) * len(self.columns) > 12_000_000:
            raise Limit
        best = None
        for choice in permutations(pivots):
            first = dict.fromkeys(x for row in choice for x in row if type(x) is int)
            rename = {x: i for i, x in enumerate(first)}
            candidate = sorted((packed(row, rename), count) for row, count in connected)
            if best is None or candidate < best:
                best, order = candidate, list(first)
        # Equal one-label signatures are freely exchangeable.
        return order + sorted(singles, key=lambda x: sorted(singles[x]))

    def commit(self, stream):
        """Append a framed answer to a caller-owned, whole-cohort hash."""
        order = self.order()
        if len(order) != len(self.labels) or set(order) != self.labels:
            raise ValueError("incomplete witness")
        rename = {x: i for i, x in enumerate(order)}
        stream.update(integer(len(self.columns)))
        for column in self.columns:
            stream.update(field(column))
        stream.update(integer(self.rows) + integer(len(self.labels)))
        for part in (self.ground, {packed(row, rename): n for row, n in self.active.items()}):
            stream.update(integer(len(part)))
            for row, count in sorted(part.items()):
                stream.update(field(row) + integer(count))


def equal(first, second):
    """Check a global bijection directly against both bags without hashing."""
    if first.columns != second.columns or first.ground != second.ground or first.stats() != second.stats():
        return False
    rename = dict(zip(first.order(), second.order(), strict=True))
    if set(rename) != first.labels or set(rename.values()) != second.labels:
        raise ValueError("incomplete witness")
    rows = Counter()
    for row, n in first.active.items():
        rows[tuple(rename[x] if type(x) is int else x for x in row)] += n
    return rows == second.active
