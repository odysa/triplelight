"""Preregistered envelopes and paired workloads for the paid choice."""

from collections import Counter
from hashlib import sha256

from .protocol import RESULTS, WORLD_WIDTHS, compact, digest, indexed, show
from .shadow import WORLDS, build
from .worlds import finish, seed_chain

PUBLIC = RESULTS.parent / "paid"
ARMS = ("fifo", "barrier", "closed_fifo", "closed_barrier", "paid_fifo")
DEEP = (3, 4, 5, 8, 16, 32)
COPIES = 2
SENTINELS = 2
TAIL = 9


def delay(q, h, leaves=0):
    """Earliest with no D→T. Unused sources are isolated from the target."""
    if not 0 <= h <= q - 2:
        raise ValueError("invalid support size")
    T, D = 0, h + 1
    x = list(range(q, q + h + 2))
    v = q + h + 2
    g = [[] for _ in range(v + 1)]
    for a, b in zip([T] + x, x + [v], strict=True):
        g[a].append(b)
    g[D].extend(x[1:] + [v])
    for i in range(2, h + 2):
        g[i - 1].append(T)
        path = list(range(len(g), len(g) + i))
        g.extend([] for _ in path)
        for a, b in zip([i - 1] + path, path + [v], strict=True):
            g[a].append(b)
    for s in range(D + 1, q):
        g[s].append(s)
    return finish(g, list(range(q)), v, False, leaves)


def shuffled(q, rate):
    """Small held-out cyclic controls, generated without a platform RNG."""
    n = q + 6
    state = q + 1024 * rate
    g = [[] for _ in range(n)]
    for row in g:
        for j in range(n):
            state = (1664525 * state + 1013904223) % (1 << 32)
            if state * 100 < rate * (1 << 32):
                row.append(j)
    return finish(g, list(range(q)), n - 1, False, 0)


def roster():
    for ticket, world in indexed():
        yield ("prior", *ticket), world
    for q in WORLD_WIDTHS:
        for n in (0, 8):
            for phase in WORLDS:
                w = build(q, 1, n, 1, 0, phase)
                yield ("fixed", q, n, phase), (w.rows, w.seeds, w.target)
            for h in sorted({0, q // 2 - 1, q // 2, q - 2}):
                yield ("delay", q, n, h), delay(q, h, n)
        yield ("forward", q), seed_chain(q, True)
        for rate in (5, 15, 40):
            yield ("random", q, rate), shuffled(q, rate)


def registration():
    counts = Counter()
    commitment = sha256()
    n = 0
    for ticket, world in roster():
        n = max(n, len(world[0]))
        counts[ticket[0]] += 1
        commitment.update(compact((ticket, digest(world))) + b"\n")
    return dict(
        format="paid-seed-v1",
        policies=list(ARMS),
        gate="2*(1+popcount(returned))<=q",
        cases=sum(counts.values()),
        families=counts,
        largest=n,
        sha256=commitment.hexdigest(),
        deep_widths=list(DEEP),
        deep_clones=COPIES,
        deep_sentinels=SENTINELS,
        deep_tail=TAIL,
        direct="all 15872 V37 graph and source orders",
        delay="all h=0..q-2 for q=3..32, zero extra leaves",
        worker="one synthetic cut, one power-of-two weight per source",
    )


if __name__ == "__main__":
    show(registration())
