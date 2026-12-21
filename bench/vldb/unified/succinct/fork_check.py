"""Recover ordered (PS rank, object code) associations without Rust paths."""

from array import array
from hashlib import sha256
import struct

from band_score import ceiling, words
from evidence import require
from forest_score import support_bytes, symbols
from joint_check import alphabet, width


def source_pairs(path):
    triples = list(struct.iter_unpack("<QQQ", path.read_bytes()))
    triples.sort(key=lambda t: (t[1], t[0], t[2]))
    alphabet = sorted({t[2] for t in triples})
    codes = {key: i for i, key in enumerate(alphabet)}
    bits = width(len(alphabet))
    result = array("Q")
    previous = None
    row = -1
    for s, p, o in triples:
        row += int(previous != (p, s))
        previous = (p, s)
        result.append((row << bits) | codes[o])
    return result


def marker(blob, start, n):
    return blob[start:start + ceiling(n, 8)]


def bit(buf, i):
    return (buf[i // 8] >> (i % 8)) & 1


def propagate(tags, fmt, left, right, shift):
    out = array("Q")
    for j, item in enumerate(tags):
        if fmt == 0 or (fmt == 1 and not bit(right, j)) or (fmt == 2 and bit(left, j)):
            out.append(item)
    for j, item in enumerate(tags):
        if fmt == 0 or bit(right, j):
            out.append(item | (1 << shift))
    return out


def check_suffix(tags, blob, start, n, rem, expected):
    if rem:
        bits = marker(blob, start, n)
        require(int.from_bytes(bits, "little").bit_count() == len(tags), "packet count")
        values = symbols(blob, start + 8 * words(n), n, 1 << rem, lsd=False)
        pairs = array("Q")
        packet = -1
        for j, digit in enumerate(values):
            packet += bit(bits, j)
            require(0 <= packet < len(tags), "packet boundary")
            pairs.append(tags[packet] | digit)
    else:
        pairs = tags
    require(len(pairs) == len(expected) == n, "edge count")
    require(all(i == j for i, j in zip(sorted(pairs), expected, strict=True)),
            "decoded incidence matrix differs from SPO source")


def conditional(blob, start, n, fmt, expand):
    exceptions = marker(blob, start, n)
    e = int.from_bytes(exceptions, "little").bit_count()
    start += 8 * words(n)
    residual = marker(blob, start, e) if fmt < 6 else b""
    k = int.from_bytes(residual, "little").bit_count()
    start += 8 * words(e) if fmt < 6 else 0
    a, b = {3: (n - e + k, e), 4: (e, n - e + k), 5: (n - k, n - e + k),
            6: (n, e), 7: (e, n)}[fmt]
    require(0 < a <= n and 0 < b <= n and n < a + b < 2*n, "invalid ternary level")
    if not expand:
        return start, a, b, None, None
    table = {3: (1, 2, 3), 4: (2, 1, 3), 5: (3, 1, 2), 6: (1, 3, 3), 7: (2, 3, 3)}[fmt]
    left = bytearray(ceiling(n, 8))
    right = bytearray(len(left))
    at = 0
    for i in range(n):
        category = 0
        if bit(exceptions, i):
            category = 1 + (bit(residual, at) if fmt < 6 else 0)
            at += 1
        state = table[category]
        left[i//8] |= (state & 1) << (i%8)
        right[i//8] |= (state >> 1) << (i%8)
    require(at == e, "residual positions")
    require(int.from_bytes(left, "little").bit_count() == a, "left projection")
    require(int.from_bytes(right, "little").bit_count() == b, "right projection")
    return start, a, b, left, right


def inspect(blob, expected=None, *, profile=False):
    wrapped = blob[:8] == b"TLSUCC13"
    base = 8 if wrapped else 0
    tag, n, m = struct.unpack_from("<8sQQ", blob, base)
    require(tag in (b"TLSUCC03", b"TLSUCC10"), tag)
    s, start = alphabet(blob, base + 24)
    p, start = alphabet(blob, start)
    o, start = alphabet(blob, start)
    signed = tag == b"TLSUCC10"
    r, k = struct.unpack_from("<QQ", blob, start) if signed else (0, 0)
    start += support_bytes(signed, s, p, m, k, r)
    return inspect_tree(blob, start, wrapped, n, m, o, expected, profile=profile)


def inspect_tree(blob, start, wrapped, n, m, o, expected, *, profile=False):
    """Audit a complete projected tail beginning at byte offset start."""
    tape_sha256 = sha256(blob[start:-8]).hexdigest()
    depth = struct.unpack_from("<Q", blob, start)[0] if wrapped else 0
    start += 8 * wrapped
    d = width(o)
    require(int(wrapped) <= depth <= d, depth)
    tags = array("Q", (i << d for i in range(m))) if expected is not None else None
    active = [m]
    formats = []
    rights = []
    for level in range(depth):
        fmt, = struct.unpack_from("<Q", blob, start)
        require(0 <= fmt <= 7, fmt)
        start += 8
        count = active[-1]
        if fmt >= 3:
            start, l, r, left, right = conditional(blob, start, count, fmt, tags is not None)
            forks = l + r - count
        else:
            stride = 8 * words(count)
            left = marker(blob, start, count) if fmt == 2 else None
            right = marker(blob, start + (fmt - 1) * stride, count) if fmt else None
            start += fmt * stride
            r = int.from_bytes(right, "little").bit_count() if fmt else count
            if fmt == 2:
                a, b = (int.from_bytes(x, "little") for x in (left, right))
                require((a | b).bit_count() == count, "missing active parent")
                forks = (a & b).bit_count()
            else:
                forks = 0 if fmt == 1 else count
        rights.append(r)
        active.append(count + forks)
        formats.append(fmt)
        if tags is not None:
            tags = propagate(tags, min(fmt, 2), left, right, d - level - 1)
            require(len(tags) == active[-1], "active count")
    rem = d - depth
    if depth == d and wrapped:
        require(active[-1] == n and start + 8 == len(blob), "implicit leaf count")
    else:
        require(start + 8 * (1 + rem) * words(n) + 8 == len(blob), "suffix extent")
    if tags is not None:
        check_suffix(tags, blob, start, n, rem, expected)
    result = (n, m, o, depth, "/".join(map(str, active)), "".join(map(str, formats)), tape_sha256)
    return result + (("/".join(map(str, rights)),) if profile else ())


def price(n, o, active, *, binary=False):
    bits = width(o)
    require(len(active) == bits + 1 and active[-1] == n, "complete support sequence")
    flat = 8 * words(n) * (1 + bits)
    prices = [flat]
    planes = []
    prefix = 16
    for level, (before, after) in enumerate(zip(active, active[1:]), 1):
        require(before <= after <= min(2 * before, n), "incorrect live count")
        count = 2
        if not binary:
            count = 1 if after == before else 0 if after == 2 * before else 2
        planes.append(str(count))
        prefix += 8 + count * 8 * words(before)
        rem = bits - level
        suffix = 8 * words(n) * (1 + rem) if rem > 0 else 0
        prices.append(prefix + suffix)
    return prices, "".join(planes)
