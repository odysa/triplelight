"""Select a column with no meeting among at most two distinct labels.

The forced-vertex bound is classical. See Bannach et al. (2022), §4.2.
This version keeps original edge witnesses for each forced vertex.
"""

from collections import OrderedDict
from itertools import islice


class Disjoint:
    """Find an actual disjoint column via forced labels in a rank-two hypergraph.

    Equal sets are coalesced for degrees but retain separate members.
    Ordered dictionaries support constant-time access to a bounded prefix.
    """

    def __init__(self):
        self.groups = {}
        self.neighbors = {}
        self.heavy = OrderedDict()
        self.light = OrderedDict()
        self.singles = OrderedDict()
        self.mass = 0

    def _refresh(self, pair):
        if any(v in self.heavy for v in pair):
            self.light.pop(pair, None)
        else:
            self.light[pair] = None

    def _change(self, v, pair, adding):
        incident = self.neighbors.setdefault(v, OrderedDict())
        if adding:
            incident[pair] = None
        else:
            del incident[pair]
        old = v in self.heavy
        new = len(incident) > 2
        if old != new:
            if new:
                self.heavy[v] = None
            else:
                del self.heavy[v]
            for other in incident:
                self._refresh(other)
        if not incident:
            del self.neighbors[v]

    def add(self, target, labels, weight):
        self.mass += weight
        key = tuple(sorted(labels))
        group = self.groups.setdefault(key, OrderedDict())
        group[target] = None
        if len(group) > 1:
            return
        if len(key) == 1:
            self.singles[key] = None
        if len(key) == 2:
            for v in key:
                self._change(v, key, True)
            self._refresh(key)

    def remove(self, target, labels, weight):
        self.mass -= weight
        key = tuple(sorted(labels))
        group = self.groups[key]
        del group[target]
        if not group:
            del self.groups[key]
            if len(key) == 1:
                del self.singles[key]
            if len(key) == 2:
                for v in key:
                    self._change(v, key, False)
                self.light.pop(key, None)

    def disjoint(self, labels):
        def consider(keys, bound):
            for key in islice(keys, bound):
                if labels.isdisjoint(key):
                    return next(iter(self.groups[key]))
            return None

        if () in self.groups:
            return next(iter(self.groups[()]))
        one = consider(self.singles, 3)
        if one is not None:
            return one
        for v in islice(self.heavy, 3):
            if v not in labels:
                found = consider(self.neighbors[v], 3)
                if found is None:
                    raise ArithmeticError("a heavy vertex must have a disjoint incident pair")
                return found
        return consider(self.light, 5)
