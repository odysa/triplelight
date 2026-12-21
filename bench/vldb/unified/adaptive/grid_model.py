"""Bounds on pending triples and unresolved subtrees for ordered scans."""
from operator import itemgetter
from math import comb, isqrt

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


def cube_rank(leaves, q, order, predicates=None):
    """Unemitted rows immediately after a leaf opens, before local draining."""
    key = KEYS[order]
    d = key((q,predicates or q,q))
    opened = peak = 0
    for (x,y,z),n in sorted((key(d.low),n) for n,d in leaves):
        opened += n
        peak = max(peak,opened - ((x*d[1]+y)*d[2]+z))
    require(opened == q*q*(predicates or q), "cube size")
    return peak


def adaptive_limits(n,k,batch,order,cuts):
    """Bounds using only a census of the cuts, independent of their corners."""
    strips = ceiling(n,k)
    u = cuts["largest"]
    f = cuts["windows"]
    g = cuts["groups"]
    h = cuts["mixed"]
    c = cuts["extra"]
    require(0 < f <= h <= g <= strips and 0 <= c == g-h and 0 < u <= strips, "window census")
    active = min(strips, (5*u, 2*u+3*g, 2*h+3*u, 2*h+3*f, 2*g+c+3*u, 5*g)[order])
    heads, width = 1, 1
    while width < strips:
        width *= 64
        # Include every subtree spanning a source or an OPS band boundary.
        heads += 63*min(ceiling(strips,width),active+f+g)
    return dict(active_bound=active, head_bound=min(strips,heads),
                pending_bound=min(n,active*min(k,batch)))


def episodes(total, online):
    """Epoch capacity, actual number of strips and predicate cutoff."""
    used = 0
    while used < total:
        e = max(1,used) if online else total
        r = 1
        while r**3 < e:
            r *= 2
        actual = min(total-used,e)
        yield e,actual,r
        used += actual


def adaptive_dimensions(n,k,batch,mode,predicates=None):
    """Input-independent bounds. An optional global cardinality tightens them."""
    require(n > 0 and 0 < k < 1 << 32 and batch > 0 and mode in ("auto","online","monge","rolling","elastic","dynamic","overlap","sliding"), "dimensions")
    require(predicates is None or predicates > 0, "predicate cardinality")
    strips = ceiling(n,k)
    largest = budget = epochs = 0
    for e,actual,r in episodes(strips,mode in ("online","rolling","dynamic","sliding")):
        t = min(predicates or r,r)
        m = min(actual,ceiling(isqrt(e*t-1)+1,r)*r)
        largest = max(largest,m)
        budget += min(actual,m*actual//e + t)
        epochs += 1
    # A single per-order envelope suffices for capacity planning.
    active = min(strips,max(5*largest,3*largest+3*budget,5*budget))
    return dict(epochs=epochs, largest=largest, groups=budget, source_rows=min(n,largest*k),
                live_bytes=24*min(n,active*min(k,batch)))


def weighted_bound(q,t,k,w):
    """[0,q) x [0,t) x [0,q), with each predicate cut counted w times."""
    n = q*q*t
    require(q > 1 and t > 0 and w > 0 and k > 1 and n % k == 0, "weighted cuts")
    score = 0
    for j in range(1, 2*q + w*t):
        near = sum(comb(j-w*p+1,2) for p in range(min(t,ceiling(j,w))))
        if near >= k:
            break
        score += k-near
    return ceiling((n//k)*score,2*(q-1)+w*(t-1))
