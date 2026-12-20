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
    # back onto the frontier after a negative one-hop reverse proof.
    pair = g.fresh(2)
    for root in pair:
        g.edges.update((root, v) for v in g.fresh(n))
    yield Batch("span-interleaved", n, [(pair[i % 2], targets[i]) for i in order])
