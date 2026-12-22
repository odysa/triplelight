"""Independent Python image and objective for invariant interval partitions."""

from functools import reduce
from itertools import accumulate
from math import gcd
from struct import pack

from lane_budget import mark_count, ordinary
from lane_partitions import dynamic


def cycles(p):
    found = set()
    for i in range(len(p)):
        if i in found:
            continue
        line = []
        x = i
        while x not in found:
            line.append(x)
            found.add(x)
            x = p[x]
        assert x == i
        yield line


def inverse(p):
    return sorted(range(len(p)), key=p.__getitem__)


def words(bits, length):
    return [(bits >> start) & (2**64-1) for start in range(0, length, 64)]


def mask(indices):
    return sum(1 << i for i in indices)


def encode(p, result, boundaries, directions):
    """Reconstruct the entire wire from two bit sets and the source."""
    n = len(p)
    width = result["width"]
    decoder = result["decoder"]
    mixed = decoder == "Mixed"
    starts = list(range(0, n, width)) if width else [
        i for i in range(n) if boundaries >> i & 1]
    assert (not n or starts[0] == 0) and (not width or not boundaries)
    rank = {x: i for i, x in enumerate(starts)}
    r = len(rank)
    assert r == result["representatives"]
    assert directions < (1 << r) and (mixed or not directions)
    ends = dict(zip(starts, starts[1:]+[n]))
    for a in starts:
        assert ends[p[a]] == p[a]+ends[a]-a
        assert all(p[x] == p[a]+x-a for x in range(a, ends[a]))
    q = [rank[p[x]] for x in starts]
    flipped = set()
    if decoder == "Subject":
        q = inverse(q)
    physical = q.copy()
    previous = {}
    if decoder != "Dual":
        for cycle in cycles(q):
            anchors = cycle[::16]
            if len(cycle) > 16:
                previous.update(zip(anchors, anchors[-1:]+anchors[:-1]))
            for offset in range(0, len(cycle), 16):
                sources = cycle[offset:offset+16]
                signs = {directions >> x & 1 for x in sources}
                assert len(signs) == 1
                if signs.pop():
                    path = sources[:1]+sources[:0:-1]+[q[sources[-1]]]
                    for i, j in zip(path, path[1:]):
                        physical[i] = j
                        flipped.update(range(starts[i], ends[starts[i]]))
    assert len(previous) == result["points"]
    index = ("Posting", "Subject", "Mixed", "Dual").index(decoder)
    out = bytearray(pack("<8s6I", b"TLQS0001", n, r, width, len(previous), index, 0))

    def append(items, code="I"):
        out.extend(pack(f"<{len(items)}{code}", *items))

    def column(flags, size, values):
        data = words(flags, size)
        append(data, "Q")
        append(list(accumulate(map(int.bit_count, data), initial=0))[:-1])
        append(values)

    if not width:
        column(boundaries, n, starts)
    append(physical)
    if decoder == "Dual":
        append(inverse(q))
    if previous:
        column(mask(previous), r, [previous[x] for x in sorted(previous)])
    if mixed:
        append(words(directions, r), "Q")
    return bytes(out), flipped


def chunks(n):
    return (n+63)//64


def cost(period, cursor, mask_bytes):
    """Two prices for requests on this original directed edge."""
    if period <= 16:
        scan = period*(4+mask_bytes)
        return ((4, scan), (scan, 4+2*mask_bytes))
    left = cursor % 16
    right = min(period-cursor, 16-left)
    walk = 4*(left+right)
    ordinary = walk+right*8+8
    switched = walk+8*(left+1)+(8 if left else right*8)
    short = 28 if left == 0 and right > 1 else 20
    return ((4, ordinary), (switched, short))


def prices(p, histogram, flipped=()):
    """Work directly on physical lane occurrences, without interval ranks."""
    raw = list(cycles(p))
    masked = any(len(c) > 16 for c in raw)
    groups = []
    direct = backward = current = 0
    last = []
    for lane in raw:
        if [x+1 for x in last] != lane:
            groups.append((len(lane), []))
        last = lane
        values = []
        for step, x in enumerate(lane):
            if step % 16 == 0:
                values.append([0, 0])
            f, b = histogram[x, 0], histogram[p[x], 1]
            walk = cost(len(lane), step, 8*masked)
            for variant, (a, z) in enumerate(walk):
                value = f*a+b*z
                values[-1][variant] += value
                if variant == (x in flipped):
                    current += value
            direct += walk[0][0]*f+walk[0][1]*b
            backward += cost(len(lane), len(lane)-step-1, 8*masked)[0][1]*f+4*b
        groups[-1][1].append(values)
    calls = sum(histogram.values())
    return groups, dict(Posting=direct, Subject=backward, Dual=4*calls, Mixed=current+8*calls)


def options(p, histogram):
    """Generate the full objective at each size, including dominated splits."""
    n = len(p)
    groups, totals = prices(p, histogram)
    calls = sum(histogram.values())
    h = reduce(gcd, (len(g) for _, g in groups), 0) or 1
    charges = ordinary([(period, dynamic(part)) for period, part in groups])
    for width in [0]+[d for d in range(1, h+1) if h % d == 0]:
        steps = [(length, g, width or len(g)) for length, g in groups]
        r = sum(length*(len(g)//k) for length, g, k in steps)
        m = sum(mark_count(length)*(len(g)//k) for length, g, k in steps)
        cuts = 0 if width else 12*chunks(n)+4*r
        marker = 0 if not m else 12*chunks(r)+4*m
        overhead = 0 if width else 20*calls
        for index, decoder in enumerate(("Posting", "Subject", "Mixed", "Dual")):
            if index == 2 and width == 0:
                for amount, score in charges.items():
                    yield score+28*calls, amount+12*chunks(n), index, 0
                continue
            if index == 2:
                score = 8*calls
                for _, lanes, k in steps:
                    for base in range(0, len(lanes), k):
                        for gap in zip(*lanes[base:base+k]):
                            score += min(map(sum, zip(*gap)))
            else:
                score = totals[decoder]
            amount = cuts+(8*r if index == 3 else 4*r+marker)+8*chunks(r)*(index == 2)
            yield score+overhead, amount, index, -width


def optimum(frontier, mode, cap):
    def eligible(c):
        _, size, decoder, neg_width = c
        if size > cap:
            return False
        if mode == "all" or mode == "single" and decoder != 3:
            return True
        if "-" not in mode:
            return False
        shape, name = mode.split("-")
        return name == ("posting", "subject", "mixed", "dual")[decoder] and (
            shape == "raw" and neg_width == -1 or shape == "aligned" and neg_width < 0
            or shape == "variable" and neg_width == 0)

    return min(filter(eligible, frontier), default=None)
