"""Reuse a nearly universal reverse arrival for the rest of one row."""
from collections import defaultdict

from .activation import _Layer


class Quorum:
    def __init__(self, n, stats, dense):
        self._stats = stats
        self._n = n
        self._minimum = (n + 1) // 2 if dense else n + 1
        self._seen = defaultdict(set)
        self._layers = {}
        self._current = ()
        self._lock = None
        self._full = False

    def observe(self, j, vertex):
        hits = self._seen[vertex]
        if j in hits:
            return
        hits.add(j)
        if len(hits) == self._minimum:
            layer = self._layers[vertex] = _Layer(self._n, self._stats)
            for slot in hits:
                layer.erase(slot)
            self._stats.dense_slots += self._n
            if vertex in self._current:
                self._consider(vertex)
        elif len(hits) > self._minimum:
            self._layers[vertex].erase(j)
        if len(hits) == self._n and vertex in self._current:
            self._full = True

    def _consider(self, vertex):
        if len(self._seen.get(vertex, ())) == self._n:
            self._full = True
        elif self._lock is None and vertex in self._layers:
            self._lock = self._layers[vertex]
            self._stats.locks += 1

    def start(self, row):
        self._current = row
        self._lock = None
        self._full = False
        for vertex in row:
            self._consider(vertex)

    def refresh(self, j, reverse, forward):
        for vertex in reverse:
            self.observe(j, vertex)
        for vertex in forward:
            self._consider(vertex)

    def complete(self):
        if self._full:
            self._stats.universal_skips += 1
        return self._full

    def missing(self, start):
        if self._lock is None:
            return start
        j = self._lock.successor(None, start)
        if j > start:
            self._stats.dense_jumps += 1
        else:
            self._stats.dense_misses += 1
        return j
