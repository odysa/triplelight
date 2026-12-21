"""Bounds on pending triples and unresolved subtrees for ordered scans."""
from operator import itemgetter
from math import comb

from panel import require

KEYS = tuple(itemgetter(*p) for p in ((0,1,2), (0,2,1), (1,0,2), (1,2,0), (2,0,1), (2,1,0)))


def ceiling(n, d):
    return (n + d - 1) // d


def bounds(n, k, r, batch, order):
    """Independent of values, including arbitrary primary and secondary ties."""
    require(0 < k < 1 << 32 and r > 0 and r & (r-1) == 0 and n > 0 and batch > 0, "dimensions")
    width = k*r*r
    require(24*width < 1 << 63, "oversized source window")
    windows, strips = ceiling(n,width), ceiling(n,k)

    def active(g):
        # A subtree spanning g strips lies in one OPS band if g <= r.
        count = ceiling(strips,g)
        if g > r:
            return count
        u = r//g
        window, groups = r*u, r*windows
        cases = (5*window, 2*window + 3*groups,
                 2*windows*u + 3*window, 2*windows*u + 3*windows,
                 2*groups + 3*window, 5*groups)
        return min(count,cases[order])

    # Each occupied frontier position descends from expanded ancestors
    # straddling the same threshold. Count the potential child slots.
    heads, g = 1, 1
    while g < strips:
        g *= 64
        heads += 63*active(g)
    slots = min(n,active(1)*min(k,batch))
    return dict(source_window=width, source_windows=windows, active_bound=active(1),
                pending_bound=slots, head_bound=min(strips,heads))


def fences(leaves, batch, order):
    """Sweep closed lexicographic intervals, admitting starts before equal ends."""
    events = []
    key = KEYS[order]
    for n,desc in leaves:
        slots = min(n,batch)
        events.append((key(desc.low), -slots))
        events.append((key(desc.high), slots))
    slots = peak = count = high = 0
    for _,delta in sorted(events):
        slots -= delta
        count += 1 if delta < 0 else -1
        peak = max(peak,slots)
        high = max(high,count)
    require(slots == count == 0, "unbalanced sweep")
    return dict(fence_active=high, fence_pending=peak)


def cube_bound(q,k):
    """Single-read lower bound for the full [0,q)^3 cube of distinct points."""
    n = q**3
    require(q >= 2 and k > 1 and n % k == 0, "cube")
    # At most C(i+2,3) distinct nonnegative displacement vectors
    # have Manhattan distance below i. Sum all distance tails.
    score = sum(max(0,k-comb(i+2,3)) for i in range(1,3*q))
    return ceiling((n//k)*score,3*(q-1))


def cube_rank(leaves, q, order):
    """Unemitted rows immediately after a leaf opens, before local draining."""
    key = KEYS[order]
    opened = peak = 0
    for (x,y,z),n in sorted((key(d.low),n) for n,d in leaves):
        opened += n
        peak = max(peak,opened - ((x*q+y)*q+z))
    require(opened == q**3, "cube size")
    return peak
