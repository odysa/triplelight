"""Research reference for the two-label product count. No physical memory bound."""
from dataclasses import dataclass, field

from ..oracle.graph import Cursor, identifier
from ..oracle.rectangle import weights
from .disjoint import Disjoint


@dataclass
class Count:
    count: int = 0
    bulk: int = 0
    work: int = 0
    pivots: int = 0
    matching: int = 0
    scanned: int = 0
    restored: int = 0
    reverse_steps: dict = field(default_factory=dict, repr=False)


class _Pending:
    """Separate live columns by a paid arrival independent of their exterior labels."""

    def __init__(self, anchor):
        if anchor is not None:
            identifier(anchor)
        self.anchor = anchor
        self.plain = Disjoint()
        self.marked = Disjoint() if anchor is not None else None

    def arrived(self, cursor):
        return self.anchor is not None and self.anchor in cursor.arrived

    def group(self, cursor):
        return self.marked if self.arrived(cursor) else self.plain

    @property
    def mass(self):
        return self.plain.mass + (self.marked.mass if self.marked is not None else 0)

    def disjoint(self, row, labels):
        target = self.plain.disjoint(labels)
        if target is None and self.marked is not None and not self.arrived(row):
            return self.marked.disjoint(labels)
        return target


def count_product(graph, left, right, *, k=2, plus=True, inverse=False, matching=True, anchor=None):
    """Retain distinct rows and columns, without enumerating the Cartesian product."""
    if type(k) is not int or k not in (0, 1, 2):
        raise ValueError("this index supports at most two labels")
    pending = _Pending(anchor)
    left, right = weights(left), weights(right)
    out = Count()
    if not graph.known or not left or not right:
        if not plus:
            out.count = sum(left[v] * right[v] for v in left if v in right and v in graph.nodes)
        return out
    endpoints = left.keys() | right.keys()
    forward, reverse = graph.orient(inverse)
    ranks = {s: i for i, s in enumerate(left)}

    def new(root, adjacency):
        return Cursor(root, adjacency), set()

    def step(cursor, labels):
        v = cursor.step()
        if len(labels) < k and v is not None and v not in endpoints:
            labels.add(v)

    def decide(f, a, r, b):
        verdict = graph.free(f.root, r.root, plus)
        if verdict is not None:
            return verdict
        while True:
            if r.root in f.arrived or f.root in r.arrived or not a.isdisjoint(b):
                return True
            if pending.arrived(f) and pending.arrived(r):
                return True
            if f.done or r.done:
                return False
            step(f, a)
            step(r, b)
            out.reverse_steps[r.root] = r.length
            out.work += 2

    def reached(cursor):
        yield from cursor.arrived
        if not plus and cursor.root in graph.nodes and cursor.root not in cursor.arrived:
            yield cursor.root

    out.reverse_steps = dict.fromkeys(right, 0)
    live = {t: new(t, reverse) for t in right}
    matched = {}
    if matching:
        # Buy prefixes only. All counts belong to the row and retirement scans.
        for s, t in zip(left, right):
            if graph.free(s, t, plus) is None:
                matched[s] = new(s, forward)
                decide(*matched[s], *live[t])
                out.matching += 1

    for t, (r, b) in live.items():
        pending.group(r).add(t, b, right[t])
    for s, i in ranks.items():
        if not live:
            break
        f, a = matched.pop(s) if s in matched else new(s, forward)
        visited = {}
        while True:
            t = pending.disjoint(f, a)
            if t is None:
                hits = left[s] * pending.mass
                out.count += hits
                out.bulk += hits
                break
            out.pivots += 1
            r, b = live[t]
            # The index holds exactly the columns still unpaid in this row.
            # Remove before the reverse label set can change.
            pending.group(r).remove(t, b, right[t])
            yes = decide(f, a, r, b)
            if r.done:
                del live[t]
                for x in reached(r):
                    out.scanned += 1
                    if ranks.get(x, -1) >= i:
                        out.count += left[x] * right[t]
            else:
                visited[t] = None
                out.count += int(yes) * left[s] * right[t]
            if f.done:
                # A simultaneous reverse exhaustion has already paid this cell.
                for y in reached(f):
                    out.scanned += 1
                    if y in live and y not in visited:
                        out.count += left[s] * right[y]
                break
        out.restored += len(visited)
        for t in visited:
            r, b = live[t]
            pending.group(r).add(t, b, right[t])
    return out
