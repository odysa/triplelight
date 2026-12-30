"""Exact probe frontiers on a fixed-margin family, without graph data."""
from functools import lru_cache
from itertools import product

STRIDES = (64, 8, 1)


def check(condition):
    if not condition:
        raise ValueError("switch certificate failed")


def greedy(b, t, step, *, verify=False):
    # Probe origin = step*r bits. A window touches switch i iff its r
    # belongs to an integer interval. Emit a disjoint witness per choice.
    last = (4*t*b-64)//step
    taken = count = 0
    chosen = previous_high = -1
    for i in range(t):
        a = 4*i*b + 1
        z = a + 2*b
        lo = max(0, -((63-a)//step))
        hi = min(last, z//step)
        if lo > chosen:
            check(previous_high < lo)
            previous_high = chosen = hi
            count += 1
        if verify:
            check(lo <= chosen <= hi)
            p = step*chosen
            check(p <= a < p+64 or p <= z < p+64)
        taken += 1
    check(taken == t)
    return count


def brute_frontier(b, t, step):
    # Enumerate contiguous legal windows, independent of the interval formula.
    masks = set()
    for at in range(0, 4*t*b-63, step):
        candidates = [4*i*b+1 for i in range(t)]
        mask = sum(1 << i for i, x in enumerate(candidates)
                   if at <= x < at+64 or at <= x+2*b < at+64)
        if mask:
            masks.add(mask)
    useful = [m for m in masks if not any(m != n and m & ~n == 0 for n in masks)]

    @lru_cache(None)
    def need(remaining, allowed):
        if remaining.bit_count() <= allowed:
            return 0
        first = remaining & -remaining
        result = 1 + min(need(remaining & ~mask, allowed) for mask in useful if mask & first)
        if allowed:
            result = min(result, need(remaining ^ first, allowed-1))
        return result
    return [need((1 << t)-1, k) for k in range(t+1)]


def frontier(b, t, step):
    # DP from the right. Either omit the first gadget or probe its latest
    # available window. Later interval ends are nondecreasing.
    best = [[0]*(t+1) for _ in range(t+1)]
    for i in reversed(range(t)):
        pos = min(4*t*b-64, ((4*i+2)*b+1)//step*step)
        j = i+1
        while j < t and 4*j*b+1 < pos+64:
            j += 1
        for k in range(t-i):
            best[i][k] = 1 + best[j][k]
            if k:
                best[i][k] = min(best[i][k], best[i+1][k-1])
    return best[0]


def geometry():
    low = [(0, 1), (0, 2), (1, 0), (2, 0)]
    high = [(0, 0), (0, 2), (1, 1), (2, 0)]
    rows = []
    for bits in product((0, 1), repeat=6):
        edges = [(3*i+x,3*i+y) for i, q in enumerate(bits)
                 for x, y in (low, high)[q]]
        literal = sum(1 for u, a in edges for x, y in edges if u == x
                      for w, z in edges if z == y)
        inv = sorted(range(len(edges)), key=lambda i: edges[i][1])
        fixed = ([x for x, _ in edges], [edges[i][1] for i in inv])
        if not rows:
            common = fixed
        check(common == fixed and literal == 8*len(bits)+sum(bits))
        rows.append((bits, inv))
    for b in range(9,20):
        packed = lambda inv: sum(v << (b*i) for i, v in enumerate(inv))
        origin = packed(rows[0][1])
        for bits, inv in rows:
            delta = sum((1 << (b*4*i+1)) + (1 << (b*(4*i+2)+1))
                        for i, q in enumerate(bits) if q)
            check((packed(inv) ^ origin) == delta)


def errors():
    # Relative accuracy delta=p/q for every assignment of unread bits.
    for t in range(1,33):
        for p, q in ((0,1), (1,100), (1,50), (1,20), (1,17), (1,15)):
            u = min(t, (16*p*t)//(q-p))
            for unknown in range(t+1):
                possible = all((q-p)*(8*t+k+unknown) <= (q+p)*(8*t+k)
                               for k in range(t-unknown+1))
                check(possible == (unknown <= u))


def main():
    geometry()
    errors()
    print("b\tedges\tswitches\twords\taligned64\tbyte_origin\tbit_origin")
    for b in range(9, 20):
        for step in STRIDES:
            result = frontier(b, 16, step)
            check(result == brute_frontier(b, 16, step))
            check(result[0] == greedy(b, 16, step, verify=True))
            if b == 16:
                divisor = 1 if step == 64 else 2
                check(result == [(16-k+divisor-1)//divisor for k in range(17)])
        n = 2 << b
        t = n // 4
        counts = [greedy(b, t, step) for step in STRIDES]
        check(counts[2] <= counts[1] <= counts[0] <= n*b//64)
        print(b, n, t, n*b//64, *counts, sep="\t")


if __name__ == "__main__":
    main()
