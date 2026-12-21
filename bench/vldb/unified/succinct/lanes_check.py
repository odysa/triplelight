"""Read a pair of complete A52/A53 images without using the Rust decoder."""

from array import array
from hashlib import sha256
import struct

from band_score import words
from closure_check import labels, layout, projection, retained
from evidence import require
from forest_score import support_bytes, symbols
from joint_check import alphabet, width


def support(before, *, functional=False):
    tag, n, m = struct.unpack_from("<8sQQ", before, 8)
    require(tag in (b"TLSUCC03", b"TLSUCC10"), tag)
    s, off = alphabet(before, 32)
    p, off = alphabet(before, off)
    objects, off = alphabet(before, off)
    r, k = struct.unpack_from("<QQ", before, off) if tag == b"TLSUCC10" else (0, 0)
    off += support_bytes(tag == b"TLSUCC10", s, p, m, k, r)
    k, flags = struct.unpack_from("<II", before, off)
    if functional:
        require(1 <= flags >> 5 <= min(k, 32), flags)
        flags &= 31
    require(0 < k <= objects and flags < 32, flags)
    start, count, _ = retained(before, off+8, m, (flags >> 1) & 3, False)
    base, d, _ = projection(before, start, m, count, None, flags >> 3, False)
    return n, m, objects, off, k, flags, start, count, base, d


def localize(groups, m, live, old_kind, d, old_bytes):
    # All A52 local coordinates must be reachable. Global masks can
    # still profit from joint pricing of the support and the functions.
    union = bytearray(d)
    for _, hits in groups:
        for pos in hits:
            union[pos] = 1
    count = union.count(1)
    if old_kind or count == m:
        require(count == d, "unused local coordinates")
        return old_kind, d, old_bytes, None
    require(m-live <= count < m, "uncovered row")
    owners = array("I", (r for r, yes in enumerate(union) if yes))
    rank = array("I", [0]) * m
    for i, r in enumerate(owners):
        rank[r] = i
    for _, hits in groups:
        for i, r in enumerate(hits):
            hits[i] = rank[r]
    if count == m-live:
        return 1, count, 0, owners
    if owners[-1]-owners[0]+1 == count:
        return 2, count, 8, owners
    return 3, count, 8*(1+layout(m, count)[0]), owners


def check(before, after):
    if before[:8] not in (b"TLSUCC14", b"TLSUCC15"):
        require(before == after, "unexpected change outside the direct family")
        return dict(reason="no-direct", saved=0)
    n, m, objects, off, k, flags, start, live, base, d = support(before)
    groups = []
    at = base
    mass = 0
    for _ in range(k):
        code, size = struct.unpack_from("<II", before, at)
        require(code < objects and (not groups or code > groups[-1][0]), "label order")
        at, _, rows = labels(before, at+8, d, size, True)
        groups.append((code, rows))
        mass += size
    require(0 < mass <= n, mass)
    old = flags >> 3
    kind, d, extra, owners = localize(groups, m, live, old, d, base-start)
    g, rem = divmod(mass, d)
    summary = dict(n=n, m=m, d=d, k=k, t=mass, mask_bytes=at-start, old_kind=old, proposed_kind=kind,
                   directory=extra)
    reason = None
    if rem:
        reason = "fractional-degree"
    elif g < 1 or g > min(32, k):
        reason = "lane-count"
    else:
        sizes = [len(range(i, k, g)) for i in range(g)]
        cost = extra+8*((k+1)//2 + sum(width(x) for x in sizes)*words(d))
        summary.update(g=g, cost=cost)
        if cost >= at-start:
            reason = "price"
        else:
            for i in range(g):
                hits = [rows for _, rows in groups[i::g]]
                if sum(map(len, hits)) != d:
                    reason = "unequal-masses"
                    break
                mark = bytearray(d)
                for rows in hits:
                    for owner in rows:
                        mark[owner] = 1
                if 0 in mark:
                    reason = "collision"
                    break
    if reason is not None:
        require(before == after, reason)
        return dict(**summary, reason=reason, saved=0)
    require(after[:8] == b"TLSUCC16" and before[8:off] == after[8:off], "envelope changed")
    tag = (flags & 7) | (kind << 3) | (g << 5)
    require(struct.unpack_from("<II", after, off) == (k, tag), "group header")
    require(before[off+8:start] == after[off+8:start], "retained rows changed")
    if owners is None:
        require(before[start:base] == after[start:base], "support changed")
    elif kind == 1:
        # The complement has no serialized bytes. Check equality with
        # the omitted rows without materializing a Python set of m keys.
        _, _, members = retained(after, off+8, m, (flags >> 1) & 3, True)
        seen = bytearray(m)
        for r in members:
            seen[r] = 1
        require(all(not seen[r] for r in owners), "complement overlap")
    else:
        end, count, observed = projection(after, start, m, live, None, kind, True)
        require(end == start+extra and count == d and owners == array("I", observed), "new support")
    base = start+extra
    keys = struct.unpack_from(f"<{k}I", after, base)
    require(tuple(j for j, _ in groups) == keys, "keys changed")
    if k % 2:
        require(struct.unpack_from("<I", after, base+4*k) == (0,), "padding")
    cursor = base+8*((k+1)//2)
    # Invert every level by sequential stable scatter. The j-th direct label
    # must reconstruct exactly its original monotone list of local PS owners.
    seen = [0]*k
    h = sha256()
    for i, sigma in enumerate(sizes):
        digits = symbols(after, cursor, d, sigma, lsd=False)
        cursor += 8*words(d)*width(sigma)
        for owner, symbol in enumerate(digits):
            j = symbol*g+i
            require(j < k and groups[j][1][seen[j]] == owner, (i, symbol, j, owner))
            seen[j] += 1
            h.update(struct.pack("<II", keys[j], owner))
    require(all(count == len(rows) for count, (_, rows) in zip(seen, groups, strict=True)), "counts")
    require(cursor-start == cost and before[at:-8] == after[cursor:-8], "residual changed")
    require(len(before)-len(after) == at-start-cost, "unaccounted bytes")
    return dict(**summary, reason="accepted", recovered=sum(seen),
                sha256=h.hexdigest(), saved=len(before)-len(after))
