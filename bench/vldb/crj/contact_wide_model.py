"""Closed form payment and verdict streams at a 16-bit boundary."""

from functools import cache

from contact_memory_model import Receipts
from contact_demo import require


def shape(n, positive):
    """Sorted graph for small independent cuts or a literal BFS reference."""
    left = list(range(n + 2, 2 * n + 2))
    right = list(range(5 * n + 4, 6 * n + 4))
    x, y, d = 2 * n + 3, 2 * n + 2, 2 * n + 6
    edges = [(left[0], v) for v in range(d - 2, d + 2 * n - 1)]
    edges += [(s, x) for s in left[1:-1]]
    edges += [(left[-1], y)]
    if positive:
        edges += [(y, x)]
    for j, t in enumerate(right):
        edges += [(j + 1, t), (x, t), (d, t)]
    return left, right, edges


def count(n, positive):
    return ((1 << 64) - 1) // n * (n - int(not positive))


@cache
def replay(n, positive, cut=None, *, after=False):
    """Emit only required labels. Never enumerate the implicit product."""
    # A refused arrival is already charged, but its cell has no verdict.
    # The ordinary cutoff control stops before the next paid event instead.
    require(not after or cut == 6 * n, "unexpected charged-prefix interruption")
    r = Receipts()
    s, t = n + 2, 5 * n + 4
    x, y, d = 2 * n + 3, 2 * n + 2, 2 * n + 6
    settled = 0

    def finish():
        paid, demand, events = r.digests()
        return dict(paid_sha256=paid, demand_sha256=demand, events=events, pairs=settled)

    for k in range(n):
        pair = s + k, t + k
        r.round += 1
        r.event(pair, False, 1, d - 2 if k == 0 else (y if k == n - 1 else x))
        r.event(pair, True, 1, k + 1)

    for j in range(n):
        pair = s, t + j
        r.cell(pair)
        for order, v in enumerate((x, d), 2):
            r.round += 1
            if r.count == cut:
                return finish()
            r.event(pair, True, order, v)
            if r.count == cut:
                return finish()
            r.event(pair, False, 2 * j + order, d - 3 + 2 * j + order)
        if after and r.count == cut:
            return finish()
        r.verdict("meet")
        settled += 1

    pair = s + n - 1, t
    r.cell(pair)
    for k in (2, 3):
        r.round += 1
        if r.count == cut:
            return finish()
        r.event(pair, True, k + 2, 0)
        if r.count == cut:
            return finish()
        r.event(pair, False, k, x if k == 3 and positive else 0, k == 3 and not positive)
    r.verdict("meet" if positive else "exhaust")
    settled += 1
    if positive:
        for j in range(1, n):
            r.cell((pair[0], t + j))
            r.verdict("meet")
            settled += 1
    require(cut is None, "unsupported cutoff")
    return finish()
