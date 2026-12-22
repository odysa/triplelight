"""Expose a vertex cover, then use König's bipartite cover for overlapping search groups."""
from collections import deque
from fractions import Fraction

from ..core import factors
from ...factor_span import require


def _centers(marked, edges, neighbors, prices):
    chosen = set(marked)
    left = prices.copy()
    for x, y in sorted(edges):
        if x in chosen or y in chosen:
            continue
        increment = min(left[x], left[y])
        for v in (x, y):
            left[v] -= increment
            if left[v] == 0:
                chosen.add(v)
    missing = {v for v in chosen - marked if chosen.isdisjoint(neighbors[v])}
    repairs = set()
    while missing:
        candidates = factors(neighbors[v] for v in missing)
        candidate = min((Fraction(prices[x], len(missing & neighbors[x])), x) for x in candidates)[1]
        repairs.add(candidate)
        missing -= neighbors[candidate]
    return frozenset(chosen | repairs), frozenset(repairs)


def _augment(centers, cross, match):
    queue = deque(sorted(centers - match.keys()))
    seen = set(queue)
    parent = {}
    while queue:
        y = queue.popleft()
        for x in sorted(cross[y]):
            if x in parent or match.get(y) == x:
                continue
            parent[x] = y
            if x not in match:
                while x is not None:
                    z = parent[x]
                    match[x] = z
                    previous = match.get(z)
                    match[z] = x
                    x = previous
                return None
            y1 = match[x]
            if y1 not in seen:
                seen.add(y1)
                queue.append(y1)
    return (centers - seen) | parent.keys()


def _groups(centers, outside, neighbors):
    cross = {y: neighbors[y] & outside for y in centers}
    match = {}
    cover = _augment(centers, cross, match)
    while cover is None:
        cover = _augment(centers, cross, match)
    groups = {b: (cross[b] - cover) if b in centers else frozenset([b]) for b in sorted(cover)}
    sponsors = {b: b if b in centers else match[b] for b in groups}
    require(len(groups) * 2 == len(match) and len(set(sponsors.values())) == len(groups),
            "noninjective matching")
    require(all(groups.values()) and factors(groups.values()) == outside, "group coverage")
    require(all(cross[y] <= cover for y in centers - cover), "invalid bipartite cover")
    return groups, sponsors


class Cover:
    """All structural decisions use only the catalog and posted prices."""

    def __init__(self, rows, prices):
        self.rows = {k: frozenset(row) for k, row in rows.items()}
        vertices = factors(self.rows.values())
        require(vertices and all(1 <= len(row) <= 2 for row in self.rows.values()), "not unary or pair products")
        require(prices.keys() == vertices and all(type(n) is int and n > 0 for n in prices.values()), "bad price")
        self.prices = prices.copy()
        self.spread = Fraction(max(prices.values()), min(prices.values()))
        marked = factors(row for row in self.rows.values() if len(row) == 1)
        edges = {tuple(sorted(row)) for row in self.rows.values() if len(row) == 2}
        incidence = {v: set() for v in vertices}
        for x, y in edges:
            incidence[x].add(y)
            incidence[y].add(x)
        self.neighbors = {v: frozenset(s) for v, s in incidence.items()}
        self.centers, self.repairs = _centers(marked, edges, self.neighbors, self.prices)
        self.outside = vertices - self.centers
        require(all(self.centers & self.neighbors[v] for v in vertices - marked), "unexposable cover")
        require(all(self.neighbors[v] <= self.centers for v in self.outside), "uncovered pair")
        self.groups, self.sponsors = _groups(self.centers, self.outside, self.neighbors)

    def cost(self, group):
        return sum(self.prices[x] for x in group)
