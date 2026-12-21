"""Finite graph probes for cursor locality. No assumptions about dictionary order."""
from families import Batch


def frame_cases(g, n):
    # Simultaneously long postings with either one undisclosed rendezvous,
    # or none. For a miss both postings and their leaf lists must exhaust.
    s, gap, hit = g.fresh(3)
    a, b = g.fresh(n), g.fresh(n)
    g.edges.update((s, v) for v in a)
    g.edges.update((v, gap) for v in b)
    g.edges.update((v, hit) for v in [*b[:-1], a[-1]])
    yield Batch("span-miss", n, [(s, gap)] * 16)
    yield Batch("span-meet", n, [(s, hit)] * 16)
    yield Batch("span-inverse", n, [(hit, s), (gap, s)] * 8, inverse=True)
    # Shared roots with a mix of successful and failed direct proofs. A
    # productive first list is also present in the later negative query.
    yield Batch("span-mixed", n,
                [(s, v) for pair in zip(a[::n // 16], b[::n // 16]) for v in pair] + [(s, gap)])
    yield Batch("span-empty", n, [(gap, s)] * 16)
    yield Batch("span-star", n, [(hit, hit), (gap, gap), (s, hit), (s, gap)] * 4, plus=False)

    # Alternate lexical terms on the two sides. When dictionary rank
    # follows this order, most point tests remain inside a live frame.
    # A late overlap exercises exact positive membership as well.
    weave, reject, accept = g.fresh(3)
    alternating = g.fresh(2 * n)
    g.edges.update((weave, v) for v in alternating[::2])
    g.edges.update((v, reject) for v in alternating[1::2])
    g.edges.update((v, accept) for v in alternating[1:-1:2])
    g.edges.add((alternating[-2], accept))
    yield Batch("woven-miss", n, [(weave, reject)] * 16)
    yield Batch("woven-hit", n, [(weave, accept)] * 16)

    # A short-list control. The stride permutes a power of two, but
    # dictionary allocation may change the physical block sequence.
    m = min(1024, n // 2)
    starts, targets = g.fresh(m), g.fresh(m)
    direct, misses = [], []
    for i in range(m):
        u, v = starts[i], targets[i]
        x, y, z, w = g.fresh(4)
        g.edges.update(((u, x), (u, y), (z, v), (w, v)))
        direct.append((u, y))
        misses.append((u, v))
    order = [(i * 127) % m for i in range(m)]
    yield Batch("short-ordered", n, misses)
    yield Batch("short-strided", n, [misses[i] for i in order])
    yield Batch("short-direct", n, [direct[i] for i in order])

    # Interruption control. Alternate two roots, repeatedly force each
    # back onto the frontier after a negative reverse proof on a list of length two.
    pair = g.fresh(2)
    for root in pair:
        g.edges.update((root, v) for v in g.fresh(n))
    yield Batch("span-interleaved", n, [(pair[i % 2], targets[i]) for i in order])


def frontier_cases(g, n):
    # Advance A for part of its first list, answer an unrelated direct
    # demand, then return to A. Resumption lies before the intervening
    # root in ordinal order, regardless of dictionary allocation.
    a, b, witness, short, long = g.fresh(5)
    g.edges.update((a, v) for v in g.fresh(n))
    g.edges.update((v, short) for v in g.fresh(n // 4))
    g.edges.update((v, long) for v in g.fresh(n))
    g.edges.add((b, witness))
    restart = [(a, short), (b, witness), (a, long)]
    yield Batch("resume-root", n, restart * 8)
    yield Batch("resume-inverse", n, [(y, x) for x, y in restart] * 8, inverse=True)
    yield Batch("resume-grouped", n, [restart[i] for i in (0, 2, 1)] * 8)

    # A long first layer followed by a permutation of a disjoint second
    # layer, then many duplicates and one late cycle to the source.
    s, t = g.fresh(2)
    p, q = g.fresh(n), g.fresh(n)
    g.edges.update((s, x) for x in p)
    g.edges.update((x, q[(i * 127) % n]) for i, x in enumerate(p))
    g.edges.update((x, p[i]) for i, x in enumerate(q))
    g.edges.add((q[-1], s))
    g.edges.update((y, t) for y in g.fresh(3 * n))
    yield Batch("scrambled-tail", n, [(s, t)] * 16)
    yield Batch("scrambled-cycle", n, [(s, t), (s, s)] * 8)

    # Interleave lexical ranks at a 3:1 ratio. A lagging query can lie in
    # the interior of a gappy posting, outside the most recent frame.
    start, reject, hit = g.fresh(3)
    values = g.fresh(4 * n)
    dense = [x for i, x in enumerate(values) if i % 4]
    sparse = values[::4]
    g.edges.update((start, x) for x in dense)
    g.edges.update((x, reject) for x in sparse)
    g.edges.update((x, hit) for x in sparse[:-1])
    g.edges.add((dense[n // 2], hit))
    yield Batch("lagging-miss", n, [(start, reject)] * 16)
    yield Batch("lagging-hit", n, [(start, hit)] * 16)

    # At n=2^14 the star grows past a vector capacity as roughly n/2
    # vertices of the reverse chain have been discovered. Both chains
    # have the same disjoint graph shape but different lexical directions.
    root, ascending, descending = g.fresh(3)
    g.edges.update((root, x) for x in g.fresh(n + 1))
    g.path([*reversed(g.fresh(n)), ascending])
    g.path([*g.fresh(n), descending])
    yield Batch("growth-up", n, [(root, ascending)] * 16)
    yield Batch("growth-down", n, [(root, descending)] * 16)
