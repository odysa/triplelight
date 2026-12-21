"""Incremental meeting certificates before a bounded set of repeated labels fills."""
from .debt_bfs import _Tape


class ArrivalTape(_Tape):
    def __init__(self, key, stream, registry, side, rank):
        super().__init__(key, stream)
        self.registry, self.side, self.rank = registry, side, rank

    def advance(self):
        before = len(self.seen)
        value, done = super().advance()
        if len(self.seen) != before:
            self.registry.add(self.side, self.rank, value)
        return value, done


class Meetings:
    """Keep all light incidences and promote the first doubly repeated labels."""
    def __init__(self, limit, stats):
        self.limit, self.stats = limit, stats
        self.groups = {}, {}
        self.labels, self.known = [], set()
        self.overflow = False

    def add(self, side, index, value):
        if self.overflow:
            return
        group = self.groups[side].setdefault(value, [])
        group.append(index)
        self.stats["incidences"] += 1
        opposite = self.groups[1-side].get(value, ())
        if len(group) >= 2 and len(opposite) >= 2:
            if len(group) == 2 and value not in self.labels:
                if len(self.labels) == self.limit:
                    self.overflow = True
                    self.stats["overflow"] = 1
                else:
                    self.labels.append(value)
            return
        self.stats["emissions"] += len(opposite)
        for peer in opposite:
            pair = (peer, index) if side else (index, peer)
            self.known.add(pair)

    def ready(self, i, j):
        self.stats["sparse_tests"] += 1
        return (i, j) in self.known
