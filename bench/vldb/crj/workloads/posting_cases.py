"""Shared prefixes, separated prefixes and an early success control."""
from families import Batch


def posting_cases(graph, n, *, tails=False):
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

    if not tails:
        return

    # Only the first target is expensive in reverse. A search through
    # all free cached suffixes may perform far more CPU work than eager
    # pairing, even as it reduces the number of physical reads.
    short = graph.fresh(n-1)
    graph.edges.update(zip(graph.fresh(n-1), short))
    yield Batch("cheap-misses", n, list(zip(starts, targets[:1] + short)))


def tradeoff(graph, n):
    """Many interchangeable forward lists, shorter private reverse lists."""
    from math import isqrt

    k = isqrt(n)
    if k * k != n:
        raise ValueError("tradeoff sizes must be squares")
    starts, targets = graph.fresh(n), graph.fresh(n)
    hub, = graph.fresh(1)
    leaves = graph.fresh(n)
    incoming = graph.fresh(k)
    graph.edges.update((s, hub) for s in starts)
    graph.edges.update((hub, v) for v in leaves)
    graph.edges.update((v, t) for v in incoming for t in targets)
    yield Batch("tradeoff-forward", n, list(zip(starts, targets)))
    yield Batch("tradeoff-reverse", n, list(zip(targets, starts)), inverse=True)
