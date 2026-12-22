"""Probe whole products while paying once per exposed factor. Scalar values alone are visible."""
from collections import Counter
from dataclasses import dataclass
from functools import cache

from ..factor_span import require
from ..product_probes import minimal, recover


def factors(rows):
    return frozenset().union(*rows)


def needed(shapes, active):
    """Unique optimum among charged factor sets on one completed assignment."""
    zeros = {s - active for s in shapes if not s <= active}
    return active | factors(minimal(zeros))


def ordering(s):
    return len(s), sorted(s)


class Shapes:
    """Support search uses only the signs of the scalar labels observed so far."""

    def __init__(self, rows, history):
        require(history.keys() <= rows.keys() and all(rows.values()), "invalid shape")
        require(all(type(n) is int and n >= 0 for n in history.values()), "invalid prior")
        self.names = {k: frozenset(row) for k, row in rows.items()}
        self.all = frozenset(self.names.values())
        self.universe = factors(self.all)
        self.exposed = factors(self.names[k] for k in history)
        self.positive = factors(self.names[k] for k in history if history[k])
        zeros = {self.names[k] - self.positive for k, n in history.items() if n == 0}
        require(frozenset() not in zeros, "contradictory signs")
        self.zeros = tuple(sorted(minimal(zeros), key=ordering))
        self.by = {x: set() for x in self.universe}
        for s in self.all:
            for x in s:
                self.by[x].add(s)
        self.stats = Counter()
        self.pairs = all(len(s) <= 2 for s in self.all)

    def consistent(self, active):
        return not any(z <= active for z in self.zeros)

    def alternatives(self, x, s, active, forbidden):
        """At an extension omitting x, a different zero must certify each s containing x."""
        inside = s - active - {x}
        competitors = set().union(*(self.by[y] for y in inside)) - self.by[x]
        choices = set()
        for other in sorted(competitors, key=ordering):
            missing = other - s - active
            if not missing:
                return None
            # For each candidate zero one missing factor must come from some positive row.
            y = min(missing, key=lambda v: (len(self.by[v]), v))
            for support in self.by[y] - self.by[x]:
                more = active | support
                if more.isdisjoint(forbidden) and self.consistent(more) and not other <= more:
                    choices.add(more)
        return tuple(sorted(choices, key=ordering))

    def avoid(self, x, budget):
        require(x in self.universe - self.exposed, "factor already exposed")

        neighborhood = factors(self.by[x]) if self.pairs else frozenset([x])
        if self.pairs:
            if frozenset([x]) in self.by[x] or not neighborhood.isdisjoint(self.positive):
                return None
            possible = factors(s for s in self.all if neighborhood.isdisjoint(s))
            # Every witness uses a subset of possible. Removing positive factors
            # outside this closed neighborhood cannot help cover its neighbors.
            if x in needed(self.all, possible):
                return None
            if self.consistent(possible):
                return possible

        @cache
        def search(active):
            self.stats["states"] += 1
            require(self.stats["states"] <= budget, "activation budget")
            branch = None
            for s in sorted(self.by[x], key=ordering):
                options = self.alternatives(x, s, active, neighborhood)
                if options is None:
                    continue
                if not options:
                    return None
                if branch is None or len(options) < len(branch):
                    branch = options
            if branch is None:
                require(x not in needed(self.all, active), "avoidable witness did not omit factor")
                return active
            for more in branch:
                solved = search(more)
                if solved is not None:
                    return solved
            return None

        witness = search(self.positive)
        self.stats["hits"] += search.cache_info().hits
        search.cache_clear()
        return witness

    def avoidable(self, budget=100_000):
        out = {}
        for x in sorted(self.universe - self.exposed):
            witness = self.avoid(x, budget)
            if witness is not None:
                out[x] = witness
        return out


@dataclass(frozen=True)
class Prefix:
    paid: dict
    exposed: frozenset
    skipped: tuple
    open: tuple
    waves: tuple
    states: int


def close(rows, known, read, *, budget=100_000):
    """Open every protected support, including all rows already covered, until solved or stuck."""
    history = known.copy()
    waves = []
    states = 0
    while True:
        shape = Shapes(rows, history)
        avoidable = shape.avoidable(budget)
        states += shape.stats["states"]
        permitted = shape.universe - avoidable.keys()
        selected = [k for k, s in shape.names.items() if k not in history and s <= permitted]
        if not selected:
            break
        for k in sorted(selected):
            history[k] = read(k)
        waves.append((len(selected), len(factors(shape.names[k] for k in selected) - shape.exposed)))
    unresolved = tuple(sorted(k for k, s in shape.names.items() if k not in history
                              and shape.consistent(s | shape.positive)))
    omitted = tuple(sorted(rows.keys() - history.keys() - set(unresolved)))
    closed = {k: rows[k] for k in sorted(history.keys() | set(omitted))}
    answers = recover(closed, history)
    require(all(not answers[k] for k in omitted), "unexpected positive outside exposed set")
    paid = {k: history[k] for k in sorted(history.keys() - known.keys())}
    return Prefix(paid, shape.exposed, omitted, unresolved, tuple(waves), states)
