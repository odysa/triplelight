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


def residuals(graph, n):
    """Compose paths at a previous root, including a tempting unsound negative."""
    starts, leaves = graph.fresh(n), graph.fresh(n)
    hub, miss, exit_node = graph.fresh(3)
    trunk, distraction = graph.fresh(n), graph.fresh(5*n)
    graph.path([hub, *trunk])
    graph.edges.update((trunk[-1], target) for target in leaves)
    graph.edges.update((s, hub) for s in starts)
    # An initial failed request exhausts the hub's search. Subsequent
    # roots enter that search after a single edge. The targets are
    # different, so the opposite roles do not share their progress.
    graph.edges.update((v, t) for v in distraction for t in [miss, *leaves])
    primed = [(hub, miss), *zip(starts, leaves)]
    yield Batch("primed-forward", n, primed)
    yield Batch("primed-reverse", n, [(b, a) for a, b in primed], inverse=True)
    yield Batch("unprimed", n, primed[1:])

    # An exclusion covering the hub is insufficient while a second
    # branch is pending. Force both true and false answers, retain
    # duplicates, and revisit the same root with a different goal.
    forks, blocked = graph.fresh(n), graph.fresh(n)
    graph.edges.update((s, hub) for s in forks)
    graph.edges.update((s, exit_node) for s in forks[::2])
    graph.edges.update((exit_node, t) for t in blocked)
    graph.edges.update((v, t) for v in distraction for t in blocked)
    probes = list(zip(forks, blocked))
    yield Batch("pending-branch", n, [(hub, miss)] + probes + list(zip(forks, leaves)) + probes, control="order")


def assistance(graph, n):
    """Measure a missed relay, wrong first choices, and repeated helper exposure.

    Store IDs can be assigned in a different order from these RDF terms.
    Only the Rust graph tests assert exact directional ranks.
    """
    s, h, b = graph.fresh(3)
    incoming = graph.fresh(n)
    u, t, p = graph.fresh(3)
    graph.edges.update(((s, h), (s, b), (h, u), (u, t), (u, p)))
    graph.edges.update((v, t) for v in incoming)
    graph.edges.update((b, v) for v in graph.fresh(n))
    yield Batch("helper-late", n, [(s, t), (h, p)])
    yield Batch("helper-early", n, [(h, p), (s, t)])
    yield Batch("helper-transpose", n, [(p, h), (t, s)], inverse=True)

    # The first arrival can be a low-value branch. The second leads
    # directly to the goal, with no shared prefix to repay a long probe.
    other, x, y, end = graph.fresh(4)
    graph.edges.update(((other, x), (other, y), (y, end)))
    graph.edges.update((x, v) for v in graph.fresh(n))
    graph.edges.update((v, end) for v in graph.fresh(n))
    yield Batch("helper-misled", n, [(other, end)])
    # Distinct pivots repeatedly face the same helper. Nonempty bogus
    # reverse entrances compete with direct forward disproofs.
    sources = graph.fresh(n)
    shared, missed = graph.fresh(2)
    graph.edges.update((v, shared) for v in sources)
    graph.edges.update((v, missed) for v in graph.fresh(2))
    chain = graph.fresh(n)
    graph.path([shared, *chain])
    yield Batch("helper-pace", n, [(v, missed) for v in sources])
    yield Batch("helper-amortized", n, [(v, chain[-1]) for v in sources])
    # Force a close race on each schedule, including eager activation.
    for interval in (1, 2, 4):
        width = n * interval
        fan = graph.fresh(width)
        start, helper = graph.fresh(2)
        graph.edges.update((start, v) for v in [helper, *graph.fresh(width-1)])
        graph.edges.update((helper, v) for v in graph.fresh(n-1))
        graph.edges.update((v, fan[0]) for v in graph.fresh(n))
        target, = graph.fresh(1)
        graph.edges.update((v, target) for v in [*fan, start, helper])
        yield Batch(f"helper-width-{interval}", n, [(start, target)])
