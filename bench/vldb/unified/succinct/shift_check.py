"""Recover every shifted slot against an independently decoded A52 mask."""

from array import array
from hashlib import sha256
import struct

from band_score import ceiling
from closure_check import labels
from evidence import require
from lanes_check import support
from vertical_check import dimensions, vertical


def compare(before, after):
    if before[:8] not in (b"TLSUCC14", b"TLSUCC15"):
        require(before == after, "regular lane or no selected column")
        return dict(reason="outside", saved=0)
    n, _, objects, off, k, flags, _, _, start, d = support(before)
    groups = []
    cursor = start
    for _ in range(k):
        code, count = struct.unpack_from("<II", before, cursor)
        require(code < objects and (not groups or code > groups[-1][0]), code)
        cursor, _, rows = labels(before, cursor+8, d, count, True)
        require(len(rows) == count, count)
        groups.append((code, rows))
    t = sum(len(rows) for _, rows in groups)
    g = max(1, (t+d//2)//d)
    info = dict(k=k, d=d, t=t, g=g, before=cursor-start)
    require(0 < t <= n, t)
    if g > 32 or 2*g > k or ceiling(k, g) > 4096 or max(len(r) for _, r in groups) > 65535:
        require(before == after, "bounds")
        return dict(info, reason="bounds", saved=0)
    sizes = []
    for i in range(g):
        sigma = len(range(i, k, g))
        counts = array("H", [0])*d
        for _, rows in groups[i::g]:
            for r in rows:
                counts[r] += 1
        m = sum(counts)
        delta = d-counts.count(1)
        bits, tiles, _, pages = dimensions(m, sigma)
        sizes.append((sigma, m, delta, bits*tiles*8, 8*ceiling(sigma*pages, 4)))
    edits = sum(x[2] for x in sizes)
    payload = sum(x[3] for x in sizes)
    samples = sum(x[4] for x in sizes)
    directory = 8*(g+edits+ceiling(k, 2))
    cost = payload+samples+directory
    info.update(edits=edits, payload=payload, samples=samples, directory=directory, cost=cost)
    if edits == 0 or cost >= cursor-start:
        require(before == after, ("price", info))
        return dict(info, reason="price", saved=0)
    require(after[:8] == b"TLSUCC18" and before[8:off] == after[8:off], "header")
    require(struct.unpack_from("<II", after, off) == (k, flags | (g << 5)), "tag")
    require(before[off+8:start] == after[off+8:start], "support changed")
    codes = struct.unpack_from(f"<{k}I", after, start)
    require(codes == tuple(x for x, _ in groups), codes)
    if k % 2:
        require(struct.unpack_from("<I", after, start+4*k) == (0,), "key padding")
    at = start+8*ceiling(k, 2)
    seen = [0]*k
    stamp = sha256()
    for lane, (sigma, m, changes, size, index) in enumerate(sizes):
        require(struct.unpack_from("<II", after, at) == (m, changes), "lane header")
        at += 8
        breaks = dict(struct.iter_unpack("<II", after[at:at+changes*8]))
        require(len(breaks) == changes and list(breaks) == sorted(breaks) and
                all(r < d for r in breaks), breaks)
        at += changes*8
        symbols = array("H", vertical(after, at, m, sigma))
        at += size+index
        last = 0
        for row in range(d):
            end = breaks.get(row, last+1)
            require(last <= end <= m and ((row in breaks) == (end != last+1)), (row, end))
            prev = -1
            for pos in range(last, end):
                sym = symbols[pos]
                j = sym*g+lane
                require(prev < sym and groups[j][1][seen[j]] == row, (row, sym, prev))
                seen[j] += 1
                prev = sym
                stamp.update(struct.pack("<II", codes[j], row))
            last = end
        require(last == m, "extent")
    require(all(count == len(r) for count, (_, r) in zip(seen, groups, strict=True)), "counts")
    require(at-start == cost and before[cursor:-8] == after[at:-8], "retained projection")
    require(len(before)-len(after) == cursor-at, "byte accounting")
    return dict(info, reason="accepted", recovered=sum(seen), digest=stamp.hexdigest(), saved=cursor-at)
