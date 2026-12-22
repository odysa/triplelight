"""Physical and algebraic controls for sparse seed closure."""

from collections import Counter
from hashlib import sha256

from .paid_plan import PUBLIC as PAID
from .paid_plan import roster as earlier
from .protocol import WORLD_WIDTHS, compact, digest, show
from .worlds import finish

PUBLIC = PAID.parent / "pivots"
ARMS = ("paid_fifo", "paid_heads", "paid_returns", "paid_pivots")


def witness(q, r, kind):
    """An active group of r heads and q-r later senders."""
    if not 1 <= r < q:
        raise ValueError("bad width")
    T = range(r)
    end = q
    g = [[] for _ in range(q + 1)]
    for s in range(r, q):
        g[s].extend(T)
        g[s].append(end)
    if kind == "heads":
        # No forward implication among heads. Use as many backward
        # sender bits as needed to make the closing test just pass.
        c = max(0, r - (q + 1) // 2)
        for j in range(r - c, r):
            g[j].append(0)
    elif kind in ("saturated", "fork"):
        # All heads reach every later sender. The fork omits only the
        # comparability of 0 and 1, putting all heads in the middle set.
        for j in T:
            g[j].extend(k for k in range(j + 1, r) if not (kind == "fork" and j == 0 and k == 1))
            g[j].extend(range(r, q))
    else:
        raise ValueError("unknown family")
    return finish(g, list(range(q)), end, False, 0)


def roster():
    for ticket, world in earlier():
        yield ("prior", *ticket), world
    for q in WORLD_WIDTHS:
        for r in range(1, q):
            for case in ("saturated", "heads", "fork"):
                yield (case, q, r), witness(q, r, case)


def registration():
    counts = Counter()
    hashed = sha256()
    for ticket, world in roster():
        counts[ticket[0]] += 1
        hashed.update(compact((ticket, digest(world))) + b"\n")
    return dict(
        format="return-pivot-v1",
        policies=list(ARMS),
        cases=sum(counts.values()),
        families=counts,
        sha256=hashed.hexdigest(),
        paid_geometry="one unit to select plus r if counted",
        chooser="heads if c>=r-1, returns if 2c<=r-1, otherwise heads iff r*(r-c)<=E",
        direct=15872,
    )


if __name__ == "__main__":
    show(registration())
