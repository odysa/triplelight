"""Probe-family layouts for testing pricing information, independent of codecs.

These are sufficient statistics for equal profile results in a plain retained
permutation. They are neither encoded data nor a serialization test.
"""
from bisect import bisect_left
from collections import Counter
from itertools import pairwise

from ..oracle.graph import Graph
from .probes import Instance, instance


BLOCK = 256


def edges(data):
    return {(u, v) for u, targets in data.graph.forward.items() for v in targets}


def blocks(data, reverse):
    """One predicate reduces all six lexicographic orders to two sequences."""
    rows = sorted((v, u) if reverse else (u, v) for u, v in edges(data))
    return [rows[j:j + BLOCK] for j in range(0, len(rows), BLOCK)]


def profile_inputs(rows, *, adaptive):
    """Cover V5 packing and all three V6 planning policies. See HINTS.md."""
    keys, values = zip(*rows, strict=True)
    # Same leading IDs, terminal key and opposite-column multiset. The
    # predicate lane is constant even if it is the first/delta lane.
    inputs = (keys, rows[-1], sorted(values))
    if adaptive:
        # Same first value, candidate-screen prefix, gap frequencies
        # (including backward steps), dictionary cardinality and span.
        inputs += (values[:49], Counter(pairwise(values)))
    return inputs


def point_bounds(table, key):
    """Full-key branch of DiskIndex::prefix_profile for this one predicate."""
    fences = [block[-1] for block in table]
    j = bisect_left(fences, key)
    if j == len(fences):
        return 0, 0
    if fences[j] == key:
        return 1, 1
    # One boundary row is known to be strictly greater than the key.
    return 0, int(len(table[j]) > 1)


def _switches(ordinary, alternatives):
    """Derive all swap pairs once from the *public family*, never the draw."""
    base = edges(ordinary)
    roots = {s for s, _ in ordinary.rows}
    sinks = {ordinary.rows[0][1]}
    groups = []
    for i, other in enumerate(alternatives):
        changed = dict(base - edges(other))
        for first in (ordinary.gates[i], ordinary.tips[i]):
            target, = other.graph.forward[first]
            second, = [u for u, v in changed.items() if v == target]
            groups.extend(((0, first, second), (1, changed[first], target)))
            if first == ordinary.gates[i]:
                roots.add(second)
            else:
                sinks.add(changed[first])
    # Negative placeholders for a fresh global source and sink.
    support = {(-1, v) for v in roots} | {(v, -2) for v in sinks} | {(-1, -2)}
    return groups, support


def _labels(ordinary, groups, support):
    special = {v for _, u, w in groups for v in (u, w)}
    if len(special) != len(groups) * 2:
        raise ValueError("expected disjoint swaps")
    arcs = edges(ordinary) | support
    counts = [Counter(edge[j] for edge in arcs) for j in (0, 1)]
    order = sorted(ordinary.graph.nodes - special)
    before = [sum(c[v] for v in order) for c in counts]
    # A zero placeholder receives a unique vertex with one incident edge
    # each way. Keep one guard between the two mutable singleton rows.
    for side, u, v in groups:
        if counts[side][u] != 1 or counts[side][v] != 1:
            raise ValueError("expected singleton rows")
        pad = BLOCK + (64 - before[side]) % BLOCK
        order += [0] * pad + [u, 0, v]
        for j in range(2):
            before[j] += pad + 1 + counts[j][u] + counts[j][v]
    return order + [0] * BLOCK + [-1, -2]


def padded(family):
    """Materialize tiny fixtures only. Each extra bridge has two edges."""
    ordinary = instance(family)
    alternatives = [instance(family, i) for i in range(family.n)]
    groups, support = _switches(ordinary, alternatives)
    order = _labels(ordinary, groups, support)
    ids = {v: i for i, v in enumerate(order, 1) if v}
    common = {(ids[u], ids[v]) for u, v in support}
    for i, v in enumerate(order, 1):
        if not v:
            common.update(((ids[-1], i), (i, ids[-2])))

    def relabel(data):
        mapped = {(ids[u], ids[v]) for u, v in edges(data)}
        graph = Graph(range(1, len(order) + 1), list(mapped | common))
        rows = [(ids[s], ids[t]) for s, t in data.rows]
        return Instance(graph, rows, tuple(ids[x] for x in data.gates), tuple(ids[x] for x in data.tips))

    return [relabel(d) for d in (ordinary, *alternatives)], ids
