"""Independent physical audit for the two projections and their matching."""

from array import array
from itertools import groupby
import struct

from band_score import ceiling, words
from evidence import require
from forest_score import support_bytes, symbols
from joint_check import alphabet, width


def wire_shape(blob, start, n):
    mask = blob[start:start + ceiling(n, 8)]
    moved = int.from_bytes(mask, "little").bit_count()
    start += 8 * words(n)
    pages = ceiling(moved, 64)
    entries = struct.iter_unpack("<Q", blob[start:start + 8 * pages])
    length = 0
    for j, (d,) in enumerate(entries):
        size = min(64, moved - 64 * j)
        a, b = d & 255, d >> 8 & 255
        require(d >> 16 == length and 0 < max(a, b) <= 16, "wire page")
        length += ceiling(size * a, 64) + ceiling(size * b, 64)
    require(start + 8 * (pages + length) + 8 == len(blob), "wire extent")
    return mask, start, moved, 8 * length


def factors(blob, start, mask, moved, n):
    """Unpack signed moves in ordinal order. Check both involutions."""
    selected = iter(i for i in range(n) if mask[i // 8] >> (i % 8) & 1)
    f, g = array("I", range(n)), array("I", range(n))
    pages = ceiling(moved, 64)
    data = start + 8 * pages
    for j in range(pages):
        d, = struct.unpack_from("<Q", blob, start + 8 * j)
        count = min(64, moved - 64 * j)
        pos = data + 8 * (d >> 16)
        indices = [next(selected) for _ in range(count)]
        for shifts, k in ((f, d & 255), (g, d >> 8 & 255)):
            end = pos + 8 * ceiling(count * k, 64)
            values = int.from_bytes(blob[pos:end], "little")
            pos = end
            for i in indices:
                v = values & ((1 << k) - 1)
                shifts[i] = i + ((v >> 1) ^ -(v & 1))
                values >>= k
            require(values == 0, "unused wire bits")
    for i in range(n):
        require(f[f[i]] == g[g[i]] == i, "reflection law")
        require((g[f[i]] != i) == bool(mask[i // 8] >> (i % 8) & 1), "active set")
    return f, g


def source_rows(path):
    rows = list(struct.iter_unpack("<QQQ", path.read_bytes()))
    rows.sort(key=lambda x: (x[1], x[0], x[2]))
    order = sorted(range(len(rows)), key=lambda i: rows[i][2])
    reverse = array("I", [0]) * len(rows)
    for j, i in enumerate(order):
        reverse[i] = j
    return rows, order, reverse


def endpoints(blob, start, values):
    mask = blob[start:start + ceiling(len(values), 8)]
    previous = None
    for i, value in enumerate(values):
        require((mask[i // 8] >> (i % 8) & 1) == (previous != value), "endpoint cut")
        previous = value


def verify_matching(source, blob, start, d, f, g):
    rows, order, dest = source
    n = len(rows)
    blocks = ceiling(n, 1 << d)
    stride = 8 * words(n)
    p = start + stride * (1 + width(blocks))
    endpoints(blob, start, [(row[1], row[0]) for row in rows])
    endpoints(blob, p, [rows[i][2] for i in order])
    forward = symbols(blob, start + stride, n, blocks, lsd=False)
    backward = symbols(blob, p + stride, n, blocks, lsd=False)
    require(all(forward[i] == dest[i] >> d and backward[i] == order[i] >> d
                for i in range(n)), "coarse coordinates")
    # The global PS terminal order is object block by reversed label,
    # then increasing PS position. Verify each tile against an ordinary
    # sort by target position, without following either Rust selector.
    key = [int(format(i, f"0{width(blocks)}b")[::-1], 2) for i in range(blocks)]
    terminals = sorted(range(n), key=lambda i: key[forward[i]])
    base = 0
    for _, group in groupby(terminals, key=lambda i: (i >> d, forward[i])):
        target = [dest[i] for i in group]
        numeric = sorted(target)
        for k, j in enumerate(target):
            local = g[f[base + k]] - base
            require(0 <= local < len(target) and j == numeric[local], "tile matching")
        base += len(target)
    require(base == n, "every edge matched")


def inspect(blob, source=None):
    tag, base, n, m = struct.unpack_from("<8s8sQQ", blob)
    require(tag == b"TLSUCC12" and base == b"TLSUCC03", "paired layout")
    s, start = alphabet(blob, 32)
    p, start = alphabet(blob, start)
    o, start = alphabet(blob, start)
    start += support_bytes(False, s, p, m, 0, 0)
    d, = struct.unpack_from("<Q", blob, start)
    start += 8
    require(1 <= d <= 15, "block width")
    blocks = ceiling(n, 1 << d)
    wires = start + 16 * words(n) * (1 + width(blocks))
    mask, pos, moved, body = wire_shape(blob, wires, n)
    if source is not None:
        f, g = factors(blob, pos, mask, moved, n)
        verify_matching(source, blob, start, d, f, g)
    return n, m, o, d, moved, body
