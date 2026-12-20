"""Offline packed endpoint experiment with an independent bitstream decoder."""

import struct

if __package__:
    from .verify_frames import PARTIAL, PIECE, ROW, check, crc32c, decode, lane_size, read_endpoint
else:
    from verify_frames import PARTIAL, PIECE, ROW, check, crc32c, decode, lane_size, read_endpoint


read = read_endpoint
FIRST, LAST = 250, 251
RESTART = struct.Struct("<BQ")
HEADER = struct.Struct("<QQQBBB")


def lane(data, col, count):
    start = HEADER.size
    for k in range(col):
        start += lane_size(data, start, data[24 + k], count)
    return start, lane_size(data, start, data[24 + col], count)


def encode(osp, rows, local, partial):
    """Repack an already verified whole-frame endpoint as one subject range."""
    count = len(rows)
    offset, cut, last, size, crc, hits = PARTIAL.unpack_from(partial, len(partial) - PARTIAL.size)
    source = osp.data[offset:offset + size]
    check(crc32c(source) == crc and partial[24] in (254, 255), "invalid source descriptor")
    flag = source[25]
    if flag == 193:
        return None
    donor = decode(source, last + 1, osp.adaptive)
    first = partial[24] == 254
    lo, hi = (cut, last + 1) if first else (0, cut + 1)
    start, _ = lane(source, 1, last + 1)
    base = ROW.unpack_from(source)[1]
    resets = []
    if 65 <= flag <= 127:
        base = donor[lo][1]
        restart_count = source[start]
        start += 1
        for _ in range(restart_count):
            pos, value = RESTART.unpack_from(source, start)
            start += RESTART.size
            if lo < pos < hi:
                resets.append((pos - lo, value))
        bits = flag - 65
    else:
        bits = flag & 127
    low = start + lo * bits // 8
    borrowed = source[low:start + (hi * bits + 7) // 8]
    out = bytearray(PIECE.pack(offset + low, base, crc32c(borrowed), hi - lo - 1, flag, lo, len(resets)))
    out.extend((FIRST if first else LAST, local[25], partial[26], hits))
    out.extend(partial[16:24])
    for pos, value in resets:
        out.extend(RESTART.pack(pos, value))
    if hi - lo != hits:
        mask = sum(1 << j for j, (_, _, p) in enumerate(donor[lo:hi]) if p == rows[-1][0])
        check(mask.bit_count() == hits, "incorrect donor cardinality")
        out.extend(mask.to_bytes((hi - lo + 7) // 8, "little"))
    if local[25]:
        start, width = lane(local, 1, count)
        out.extend(local[8:16])
        out.extend(local[start:start + width])
    # The partial marker replaces the zero predicate width.
    residual = partial[:24] + bytes(1) + partial[25:-PARTIAL.size]
    start, width = lane(residual, 2, count - hits)
    check(start + width == len(residual), "invalid residual length")
    out.extend(residual[start:])
    return bytes(out), len(borrowed)
