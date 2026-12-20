"""Shared prefixes, separated prefixes and an early success control."""
from families import Batch


def posting_cases(graph, n):
    # Distinct demands share neither endpoint. In the first two cases
    # forward completion of all demands has 4n+1 unique events. Keeping
    # eager logical pairs buys n(2n+3) private reverse events on top.
    starts, targets = graph.fresh(n), graph.fresh(n)
    hub, = graph.fresh(1)
    leaves, fan = graph.fresh(n), graph.fresh(3*n)
    graph.edges.update((s, hub) for s in starts)
    graph.edges.update((hub, v) for v in leaves)
    graph.edges.update((v, t) for v in fan for t in targets)
    yield Batch("shared-sinks", n, list(zip(starts, targets)))
    yield Batch("shared-sources", n, list(zip(targets, starts)), inverse=True)

    # Same unreachable work profile, with no common posting to reuse.
    pairs = []
    for t in targets:
        s, middle = graph.fresh(2)
        graph.edges.add((s, middle))
        graph.edges.update((middle, v) for v in graph.fresh(n))
        pairs.append((s, t))
    yield Batch("private-sinks", n, pairs)

    # Earlier proofs may be positive, repeated or both. Include exact
    # solution duplicates and leave some targets unreachable.
    pairs = list(zip(starts, leaves))
    yield Batch("shared-hits", n, pairs + pairs + list(zip(starts, targets)), control="order")
