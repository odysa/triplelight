"""Construct paired binary32 price orders for the fixed BI11 Q4 bags."""
from struct import Struct

if not __debug__:
    raise RuntimeError("Enable assertions")

TICKS = 1 << 14
F32 = Struct("!f")


def nearest(n, d):
    q, r = divmod(n, d)
    return q + int(2*r > d or 2*r == d and q % 2 == 1)


def add(s, x):
    total = s + x
    step = 1 << max(0, total.bit_length() - 24)
    return nearest(total, step) * step


def histograms():
    # Subtract excluded product offers once per distinct feature.
    total = [0]*1000
    excluded = [[0]*1000 for _ in range(40)]
    for block in range(11):
        for local in range(1000):
            p = 80_000*block + local
            keys = {p % 40, (7*p + 3) % 40, (13*p + 11) % 40}
            for j in range(10):
                x = 50 + ((p + 880_000*j)*31) % 950
                total[x] += 1
                for key in keys:
                    excluded[key][x] += 1
    assert sum(total) == 110_000
    bags = [[n - m for n, m in zip(total, e)] for e in excluded]
    assert sum(map(sum, bags)) == 4_075_500 and all(min(row) >= 0 for row in bags)
    return bags


def numeric_order(bags):
    # Direct inclusion by numeric product, then numeric offer. IEEE packing
    # rounds after every exact addition. Recheck every multiplicity.
    observed = [[0]*1000 for _ in range(40)]
    totals = [0]*40
    pack, unpack = F32.pack, F32.unpack
    for p in range(880_000):
        if p // 1000 % 80:
            continue
        costs = [50 + (31*o) % 950 for o in range(p, 8_800_000, 880_000)]
        features = p % 40, (7*p + 3) % 40, (13*p + 11) % 40
        for k, counts in enumerate(observed):
            if k not in features:
                s = totals[k]
                for x in costs:
                    counts[x] += 1
                    s = unpack(pack(s + x))[0]
                totals[k] = s
    assert observed == bags and all(s == int(s) for s in totals)
    return [int(s) for s in totals]


def reserve(freq, mod, rem, m):
    chosen = []
    for x in range(rem, len(freq), mod):
        take = min(m - len(chosen), freq[x])
        freq[x] -= take
        chosen.extend([x]*take)
        if len(chosen) == m:
            return chosen
    raise ValueError("insufficient residue witnesses")


def prefix(freq, expand):
    # In a fixed-spacing bin a nontie has a constant increment. A midpoint
    # produces an even significand and then a fixed even increment.
    s = direct = 0
    for x, count in enumerate(freq):
        if expand:
            for _ in range(count):
                direct = F32.unpack(F32.pack(direct + x))[0]
        while count:
            u = 1 << max(0, s.bit_length() - 24)
            assert s % u == 0 and 50 <= x <= 999
            delta = nearest(x, u)*u
            batch = min(count, ((u << 24) - s) // max(x, delta))
            if not batch or (2*(x % u) == u and s % (2*u)):
                s = add(s, x)
                count -= 1
            else:
                assert add(s, x) == s + delta
                s += batch*delta
                count -= batch
    assert not expand or s == direct
    return s


def endpoints(tick, n):
    # The interval of totals giving one tick has width <8. Only the
    # center multiple of four and its neighbors can qualify.
    assert 512*TICKS < tick < 1024*TICKS and 0 < n < 8*TICKS
    center = 4*nearest(n*tick, 4*TICKS)
    assert (1 << 25) + 512*1001 <= center-4 and center+4 < 1 << 26
    return [s for s in range(center-4, center+5, 4) if nearest(s*TICKS, n) == tick]


def lower_bound(a, b):
    # Lower bound within a spacing-four bin, proved in README.
    assert a % 4 == b % 4 == 0 and a <= b
    d = (b-a)//4
    # Each fold can use one free initial parity. An odd final parity
    # forces a non-midpoint after the last reset, unavailable for flips.
    odd_ends = (a//4) % 2 + (b//4) % 2
    return d + max(0, (d + odd_ends - 1)//2)


def complete(base, shared, twos, sixes, toggles, up_count, spare, high):
    s = base
    steps = []

    def take(v):
        nonlocal s
        steps.append(v)
        s = add(s, v)

    def hit(v, up):
        if ((s+v) % 8 == 6) != up:
            take(free.pop())
        before = s
        take(v)
        assert s - before - v == (2 if up else -2)

    free = toggles[spare:]
    for i, v in enumerate(shared):
        hit(v, i < up_count)
    for v in free:
        take(v)
    assert not (twos or sixes) or s % 8 == 4
    free = toggles[:spare]
    # Consume the class requiring state four first.
    for v in (twos + sixes if high else sixes + twos):
        hit(v, high)
    for v in free:
        take(v)
    return s, steps


def witness(key, source, alternate, expand):
    n = sum(source)
    exact = sum(x*c for x, c in enumerate(source))
    tick = nearest(exact*TICKS, n)
    alt = alternate.get(key, tick)
    lo, hi = endpoints(tick, n), endpoints(alt, n)
    a = max(lo)
    b = min(hi) if alt != tick else a
    suffix = min(lower_bound(x, y) for x in lo for y in hi if x <= y)
    d = (b-a)//4
    assert (d == 0 or d >= 2) and suffix == lower_bound(a, b) <= 512

    m = 1024
    rest = source.copy()
    x = reserve(rest, 4, 2, m)
    y = reserve(rest, 8, 4, m)
    base = prefix(rest, expand)
    low = base + sum(x) + sum(y) - 2*m
    assert 1 << 25 <= base <= low < low + 4*m < 1 << 26
    assert all(low <= s <= low + 4*m and (s-low) % 4 == 0 for s in lo + hi)
    ka, kb = (a-low)//4, (b-low)//4

    six_count = (d+1)//2 - int(d % 2 == 1 and a % 8 == 4)
    two_count = d - six_count
    two = [v for v in x if v % 8 == 2]
    six = [v for v in x if v % 8 == 6]
    assert len(two) >= two_count and len(six) >= six_count
    shared = two[two_count:] + six[six_count:]
    tails = []
    for high, target in ((False, a), (True, b)):
        s, steps = complete(base, shared, two[:two_count], six[:six_count], y, ka, suffix-d, high)
        tally = rest.copy()
        direct = base
        for v in steps:
            tally[v] += 1
            if expand:
                direct = F32.unpack(F32.pack(direct + v))[0]
        assert tally == source and s == target and (not expand or direct == s)
        tails.append(steps)

    cut = 2*m - suffix
    assert tails[0][:cut] == tails[1][:cut]
    assert suffix == 0 or tails[0][cut] != tails[1][cut]
    recipe = dict(histogram=rest, common=tails[0][:cut], stock=tails[0][cut:], other=tails[1][cut:])
    record = dict(feature=key, n=n, exact=exact, base=base, stock_ticks=tick, stock_witness=a,
                  other_ticks=alt, other_witness=b, up_stock=ka, up_other=kb, suffix=suffix)
    return record, recipe
