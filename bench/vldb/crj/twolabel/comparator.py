"""Exact two-label comparator and sparse optimality certificates."""

from itertools import islice

from ..oracle.cut import Certificate, minimum
from ..oracle.graph import Cursor, LimitExceeded, complete, identifier
from ..oracle.rectangle_cut import minimum_rectangle


def tight_matching(graph, left, right, trace, k):
    """Only after replay proves a feasible full-product schedule.

    Each matched pair owns disjoint role-roots. Try to refute optimality of
    each pair's final budget with strictly shorter prefixes. Searching both
    directions through length budget - 1 costs at most twice the trace work.
    """
    paid = {}
    for _, _, _, role, root, length, _, _ in trace["events"]:
        paid[role, root] = length
    forward, reverse = graph.orient(trace["inverse"])
    total = 0
    for s, t in zip(left, right):
        budget = paid.get(("f", s), 0) + paid.get(("r", t), 0)
        if graph.free(s, t, trace["plus"]) is not None:
            if budget:
                return False
            continue
        if not budget:
            return False
        total += budget
        first = {}
        for root, other, edges in ((s, t, forward), (t, s, reverse)):
            cursor = Cursor(root, edges)
            seen = {}
            for i in range(1, budget):
                v = cursor.step()
                if cursor.done or v == other:
                    return False
                if v is not None and v not in left and v not in right and len(seen) < k:
                    seen.setdefault(v, i)
                    if v in first and first[v] + i < budget:
                        return False
            first = seen
    return total == len(trace["events"])


def _common_hub(left, right, forward, reverse):
    # A common first or second root neighbor, preceded only by dead ends,
    # supplies an exact closed form even when a full profile is too large.
    if not left.keys().isdisjoint(right):
        return None
    hub = None
    total = 0
    for factor, edges, other in ((left, forward, right), (right, reverse, left)):
        for root in factor:
            row = edges.get(root, ())
            for i, v in enumerate(row[:2], 1):
                if v in left or v in right or i > len(other):
                    return None
                if edges.get(v):
                    if hub is None:
                        hub = v
                    if hub != v:
                        return None
                    total += i
                    break
            else:
                return None
    return total


def optimum(graph, left, right, plus, inverse, k, *, max_cells=65_536, max_events=500_000, anchor=None):
    """Use original factors. Observed pivots never restrict the universe."""
    if type(k) is not int or k not in (0, 1, 2):
        raise ValueError("unsupported label count")
    if anchor is not None:
        identifier(anchor)
    if not graph.known or not left or not right:
        return 0
    if k == 0 or (k == 1 and anchor is None):
        return minimum_rectangle(graph, left, right, plus=plus, inverse=inverse,
                                 labels=bool(k), anchor=anchor, max_events=max_events).cost
    forward, reverse = graph.orient(inverse)
    hub = _common_hub(left, right, forward, reverse) if anchor is None else None
    if hub is not None:
        return hub
    if len(left) * len(right) > max_cells:
        raise LimitExceeded("offline_cells")
    endpoints = left.keys() | right.keys()

    def profiles(factor, edges):
        nonlocal max_events
        data = {}
        for v in factor:
            walk = complete(v, edges, max_events)
            max_events -= walk.length
            exterior = ((u, d) for u, d in walk.arrivals.items() if u not in endpoints)
            selected = dict(islice(exterior, k))
            if anchor in walk.arrivals:
                selected[anchor] = walk.arrivals[anchor]
            data[v] = walk, selected
        return data

    rows = profiles(left, forward)
    cols = profiles(right, reverse)
    clauses = {}
    for s, (f, a) in rows.items():
        for t, (r, b) in cols.items():
            if graph.free(s, t, plus) is None:
                meet = ((a[v], b[v]) for v in a if v in b)
                clauses[s, t] = Certificate.witnesses(f.arrivals.get(t, f.length),
                                                      r.arrivals.get(s, r.length), meet)
    return minimum(clauses).cost
