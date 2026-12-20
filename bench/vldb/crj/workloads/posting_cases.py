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


def spokes(graph, n):
    """Fix a bipartite middle and vary the order and completeness of its prior facts."""
    for name, yes in (("empty", False), ("bridge", True)):
        starts, targets = graph.fresh(n), graph.fresh(n)
        u, v = graph.fresh(2)
        graph.edges.update((s, u) for s in starts)
        graph.edges.update((v, t) for t in targets)
        graph.edges.update((u, x) for x in graph.fresh(n))
        graph.edges.update((y, v) for y in graph.fresh(n))
        if yes:
            graph.edges.add((u, v))
        pairs = [(u, v), *zip(starts, targets)]
        yield Batch(name+"-early", n, pairs)
        yield Batch(name+"-late", n, pairs[::-1])
        yield Batch(name+"-inverse", n, [(b, a) for a, b in pairs], inverse=True)

    for name, width in (("covered", 4), ("hole", 4), ("escape", 5)):
        starts, targets = graph.fresh(n), graph.fresh(n)
        left, right = graph.fresh(width), graph.fresh(4)
        graph.edges.update((s, u) for s in starts for u in left)
        graph.edges.update((v, t) for v in right for t in targets)
        for u in left:
            graph.edges.update((u, x) for x in graph.fresh(n))
        for v in right:
            graph.edges.update((y, v) for y in graph.fresh(n))
        prior = [(u, v) for u in left[:4] for v in right]
        later = list(zip(starts, targets))
        if name == "covered":
            yield Batch("covered", n, prior+later)
            yield Batch("one-unknown", n, prior[:-1]+later)
        else:
            # All observed historical cells are negative. The missing
            # fact is positive, either inside or beyond a four-slot window.
            graph.edges.add((left[-1], right[-1]))
            if name == "hole":
                prior.pop()
            yield Batch(name, n, prior+later)
    # A negative (x,x) for + must not close the two-edge path s->x->t.
    starts, targets = graph.fresh(n), graph.fresh(n)
    x, = graph.fresh(1)
    graph.edges.update((s, x) for s in starts)
    graph.edges.update((x, t) for t in targets)
    yield Batch("meeting-before-rectangle", n, [(x, x), *zip(starts, targets)])


def dependencies(graph, n):
    """Live dependency cycles, late evidence, dead ends and a long DFS chain."""
    for flavor in ("first", "last", "closed"):
        # A common target is a single reverse role. Every source first
        # reveals the next demanded source. Losing rows cannot expose
        # their last edge until all earlier distractors have been read.
        blockers = graph.fresh(n * n)
        cycle = graph.fresh(n)
        leaves = [graph.fresh(n - 2) for _ in cycle]
        t, dead = graph.fresh(2)
        winner = {"first": 0, "last": n - 1, "closed": None}[flavor]
        graph.edges.update((v, t) for v in blockers)
        for i, s in enumerate(cycle):
            graph.edges.add((s, cycle[(i + 1) % n]))
            graph.edges.update((s, v) for v in leaves[i])
            graph.edges.add((s, t if i == winner else dead))
        rows = [(v, t) for v in cycle]
        yield Batch("wheel-" + flavor, n, rows + rows, control="order")
        yield Batch("inverse-" + flavor, n, [(t, v) for v in cycle], inverse=True)

    # Neither component reaches the other. Every queried pair has a
    # successor in both directions. A cross citation alone closes no proof.
    a, b = graph.fresh(n), graph.fresh(n)
    graph.path(a + a[:1])
    graph.path(b + b[:1])
    pairs = list(zip(a, reversed(b)))
    yield Batch("two-cycles", n, pairs)
    yield Batch("two-cycles-hole", n, pairs[:-1])
    chain = graph.fresh(n)
    goal, = graph.fresh(1)
    graph.path(chain + [goal])
    graph.edges.update((v, goal) for v in graph.fresh(2*n))
    chain_rows = [(s, goal) for s in chain]
    yield Batch("chain-late", n, chain_rows)
    yield Batch("chain-early", n, chain_rows[::-1])


def cycles(graph, n):
    """Separate repeated work, cyclic negative discharge and a hidden exit."""
    # n disjoint two-cycles have one common reachable suffix. The hub
    # fact is available first, last or missing. Replacing its last edge
    # with a true exit tests invalid circular negative reasoning.
    for connected in (False, True):
        sources = graph.fresh(2*n)
        chain = graph.fresh(2*n+1)
        target, = graph.fresh(1)
        graph.path(chain)
        for s, q in zip(sources[::2], sources[1::2]):
            graph.edges.update([(s,q), (q,s), (s,chain[0]), (q,chain[0])])
        graph.edges.update((v, target) for v in graph.fresh((4*n+16)*(n+1)))
        rows = [(s, target) for s in sources]
        hub = (chain[0], target)
        if connected:
            graph.edges.add((chain[-1], target))
            yield Batch("hub-positive", n, [hub, *rows])
        else:
            yield Batch("hub-first", n, [hub, *rows])
            yield Batch("hub-last", n, [*rows, hub])
            yield Batch("hub-missing", n, rows)
            yield Batch("hub-reverse", n, [(t, s) for s, t in [hub, *rows]], inverse=True)

    # A permanent representative advances the expensive fan while
    # the second principal holds the edge that settles both demands.
    blockers = graph.fresh(n*n)
    s, q, t = graph.fresh(3)
    graph.edges.update([(s,q), (q,s), (q,t)])
    graph.edges.update((v,t) for v in blockers)
    graph.edges.update((s,v) for v in graph.fresh(n*n))
    yield Batch("expensive-first", n, [(s,t), (q,t)])
    yield Batch("cheap-first", n, [(q,t), (s,t)])

    # A directed cycle with one private tail at each root. Tails are
    # absent from the demand table, so a complete cut cannot cite them.
    ring = graph.fresh(n)
    goal, = graph.fresh(1)
    graph.path(ring + ring[:1])
    for root in ring:
        graph.path([root, *graph.fresh(n)])
    graph.edges.update((v, goal) for v in graph.fresh(2*n*n*(n+1)+1))
    yield Batch("private-tails", n, [(v,goal) for v in ring])
