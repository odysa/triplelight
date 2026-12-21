"""Exact offline rectangle comparator with no per-negative demand arcs."""
from itertools import chain

from .cut import Allocation, Certificate, PrefixCut
from .graph import complete, identifier
from .rectangle import require_source_edge, weights


class _Intervals:
    """A selected range implies all of its target-exhaustion leaves."""

    def __init__(self, cut, leaves):
        self.cut = cut
        self.size = 1 << (len(leaves) - 1).bit_length()
        self.nodes = [None] * (2 * self.size)
        self.nodes[self.size:self.size + len(leaves)] = leaves
        for i in reversed(range(1, self.size)):
            a, b = self.nodes[2 * i:2 * i + 2]
            if a is None or b is None:
                self.nodes[i] = a if b is None else b
            else:
                v = self.nodes[i] = cut.node()
                cut.imply(v, a)
                cut.imply(v, b)

    def require(self, source, start, stop):
        lo, hi = self.size + start, self.size + stop
        while lo < hi:
            if lo & 1:
                self.cut.imply(source, self.nodes[lo])
                lo += 1
            if hi & 1:
                hi -= 1
                self.cut.imply(source, self.nodes[hi])
            lo //= 2
            hi //= 2


def _common_first(left, right, forward, reverse, anchor):
    """The first event at every root reaches one common exterior vertex."""
    row = forward.get(next(iter(left)))
    if not row or row[0] in left or row[0] in right:
        return False
    if anchor is not None and row[0] != anchor:
        return False
    return all(edges.get(root) and edges[root][0] == row[0]
               for factor, edges in ((left, forward), (right, reverse)) for root in factor)


def minimum_rectangle(graph, left, right, *, plus=True, inverse=False, labels=False, anchor=None,
                      source_credit=False, max_events=500_000):
    """Generate only positive pairs and free exceptions. Complete walks are untimed."""
    if anchor is not None:
        identifier(anchor)
        labels = True
    left, right = weights(left), weights(right)
    if source_credit:
        require_source_edge(graph, left, anchor, inverse)
    if not left or not right or not graph.known:
        return Allocation(dict.fromkeys(left, 0), dict.fromkeys(right, 0))
    forward, reverse = graph.orient(inverse)
    if (labels and not source_credit and (plus or left.keys().isdisjoint(right))
            and _common_first(left, right, forward, reverse, anchor)):
        # Missing k > 0 sources forces every target to buy at least k+1
        # events. The symmetric argument handles missing targets.
        return Allocation(dict.fromkeys(left, 1), dict.fromkeys(right, 1))

    profiles, marks, selected = {}, {}, {}
    for role, factor, edges in (("f", left, forward), ("r", right, reverse)):
        profiles[role], marks[role], selected[role] = {}, {}, {}
        for v in factor:
            walk = complete(v, edges, max_events)
            max_events -= walk.length
            profiles[role][v] = walk
            marks[role][v] = {walk.length}
            if anchor is not None:
                if source_credit and (role == "f" or v == anchor):
                    selected[role][v] = anchor, 0
                elif anchor in walk.arrivals:
                    selected[role][v] = anchor, walk.arrivals[anchor]
            elif labels:
                for node, k in walk.arrivals.items():
                    if node not in left and node not in right:
                        selected[role][v] = node, k
                        break

    positives, exceptions = {}, {}
    targets = list(right)
    ranks = {t: j for j, t in enumerate(targets)}
    for s, f in profiles["f"].items():
        special = []
        if not plus and s in right:
            special.append(ranks[s])  # Free on or off the active graph.
        for t, a in f.arrivals.items():
            if t not in right or (not plus and s == t):
                continue
            special.append(ranks[t])
            b = profiles["r"][t].arrivals[s]
            first = selected["f"].get(s)
            last = selected["r"].get(t)
            meets = [(first[1], last[1])] if first and last and first[0] == last[0] else []
            cert = Certificate.witnesses(a, b, meets)
            positives[s, t] = cert
            for x, y in cert.clauses():
                marks["f"][s].add(x)
                marks["r"][t].add(y)
        exceptions[s] = sorted(special)

    cut = PrefixCut(marks["f"], marks["r"])
    for (s, t), cert in positives.items():
        for a, b in cert.clauses():
            cut.imply(cut.forward[s][a], cut.reverse[t][b])
    leaves = [cut.reverse[t][profiles["r"][t].length] for t in targets]
    intervals = _Intervals(cut, leaves)
    for s, special in exceptions.items():
        start = 0
        for stop in chain(special, (len(targets),)):
            intervals.require(cut.forward[s][profiles["f"][s].length], start, stop)
            start = stop + 1

    optimum = cut.solve()
    optimum.check(positives)
    # Verify all implicit negatives at once. Every unexhausted column must
    # be a free/positive exception of every unexhausted row.
    missing = {j for j, t in enumerate(targets) if optimum.reverse[t] < profiles["r"][t].length}
    for s, special in exceptions.items():
        if (optimum.forward[s] < profiles["f"][s].length
                and sum(j in missing for j in special) != len(missing)):
            raise ArithmeticError("a negative pair lacks an exhausted endpoint")
    return optimum
