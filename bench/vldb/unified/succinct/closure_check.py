"""Decode detached memberships and remap the residual rows to the source relation."""

from array import array
from hashlib import sha256
import struct

from band_score import ceiling, words
from evidence import require
from forest_score import support_bytes
from fork_check import bit, inspect, inspect_tree, marker
from joint_check import alphabet, width


def layout(m, t):
    b = (m // t).bit_length() - 1
    options = [(words(m), 0, m, 0)]
    for z in (b, b + 1):
        top, low = t + ceiling(m, 1 << z), ceiling(z * t, 64)
        options.append((words(top) + low, z, top, low))
    return min(options)


def ones(data, length):
    for i in range(length):
        if bit(data, i):
            yield i


def labels(blob, start, m, t, expand):
    slots, b, top, low = layout(m, t)
    flags = marker(blob, start, top)
    require(int.from_bytes(flags, "little").bit_count() == t, "invalid membership count")
    stop = start + 8 * slots
    offsets = blob[stop - 8 * low:stop]
    require(int.from_bytes(offsets, "little").bit_length() <= b * t, "nonzero low padding")
    if not expand:
        return stop, b, None
    positions = array("I")
    for i, pos in enumerate(ones(flags, top)):
        if b:
            byte, skip = divmod(b * i, 8)
            code = (int.from_bytes(offsets[byte:byte+8], "little") >> skip) & ((1 << b)-1)
            pos = ((pos - i) << b) + code
        require(pos < m and (not positions or positions[-1] < pos), "invalid PS rank")
        positions.append(pos)
    require(len(positions) == t, "projection dimensions")
    return stop, b, positions


def retained(blob, start, m, mode, expand):
    if mode in (0, 1):
        live = m if mode == 0 else 0
        return start, live, range(live)
    if mode == 2:
        flags = marker(blob, start, m)
        live = int.from_bytes(flags, "little").bit_count()
        require(8 * words(m) <= 8 + 8 * ceiling(m-live, 2), "unpriced dense support")
        return start+8*words(m), live, ones(flags, m) if expand else None
    require(mode == 3, "unknown row membership")
    count, = struct.unpack_from("<Q", blob, start)
    stop = start + 8 + 8*ceiling(count, 2)
    require(0 < count < m and stop-start < 8*words(m), "unpriced sparse support")
    if not expand:
        return stop, m-count, None
    omitted = struct.unpack_from("<" + str(count) + "I", blob, start+8)
    require(tuple(sorted(set(omitted))) == omitted and omitted[-1] < m, "invalid live holes")
    holes = set(omitted)
    return stop, m-count, (r for r in range(m) if r not in holes)


FIELDS = ("n", "groups", "objects", "depth", "selected", "sparse", "moved", "mask_bytes",
          "live", "live_bytes", "mask_sha256", "proof_pairs", "non_top_k")


def check(blob, expected):
    """Independently require exact physical membership on real training dumps."""
    if blob[:8] != b"TLSUCC14":
        n, m, o, h, *_ = inspect(blob, expected)
        return n, m, o, h, 0, 0, 0, 0, m, 0, "", n if expected is not None else 0, 0
    tag, n, m = struct.unpack_from("<8sQQ", blob, 8)
    require(tag in (b"TLSUCC03", b"TLSUCC10"), tag)
    s, start = alphabet(blob, 32)
    p, start = alphabet(blob, start)
    o, start = alphabet(blob, start)
    d = width(o)
    signed = tag == b"TLSUCC10"
    r, k = struct.unpack_from("<QQ", blob, start) if signed else (0, 0)
    start += support_bytes(signed, s, p, m, k, r)
    columns, flags = struct.unpack_from("<II", blob, start)
    require(0 < columns <= o, columns)
    expand = expected is not None
    start += 8
    base, live, members = retained(blob, start, m, flags >> 1, expand)
    at = base
    moved = sparse = 0
    selected = {}
    last = -1
    for _ in range(columns):
        code, t = struct.unpack_from("<II", blob, at)
        require(last < code < o and 0 < t <= m, "invalid column")
        at, b, hits = labels(blob, at+8, m, t, expand)
        last = code
        moved += t
        sparse += int(b > 0)
        selected[code] = hits
    require(moved <= n, "too many direct positions")
    non_top = 0
    suffix = None
    if expand:
        require(len(expected) == n, "edge cardinality")
        counts = [0] * o
        rank = dict((row, q) for q, row in enumerate(members))
        require(len(rank) == live, "retained count")
        suffix = array("Q")
        for pair in expected:
            code = pair & ((1 << d) - 1)
            row = pair >> d
            if code in selected:
                require(selected[code][counts[code]] == row, "detached PS ordinal")
            else:
                suffix.append((rank[row] << d) | code)
            counts[code] += 1
        require(sum(counts[c] for c in selected) == moved, "moved position count")
        top = sorted(range(o), key=lambda i: (-counts[i], i))[:columns]
        non_top = len(set(selected) - set(top))
    residual = inspect_tree(blob, at, bool(flags & 1), n-moved, live, o, suffix)
    return (n, m, o, residual[3], columns, sparse, moved, at-base, live, base-start,
            sha256(blob[base:at]).hexdigest(), n if expand else 0, non_top)
