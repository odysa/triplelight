"""Offline packed endpoint experiment with an independent bitstream decoder."""

import struct

if __package__:
    from .verify_frames import BLOCK, PARTIAL, PIECE, ROW, check, crc32c, decode
else:
    from verify_frames import BLOCK, PARTIAL, PIECE, ROW, check, crc32c, decode


FIRST, LAST = 250, 251
RESTART = struct.Struct("<BQ")
HEADER = struct.Struct("<QQQBBB")


def lane_size(data, start, flag, count):
    """Find the end of a lane without decoding its symbols."""
    if flag == 193:
        check(start + 2 <= len(data), "missing dictionary dimensions")
        n, mode = data[start:start + 2]
        size = 2 + (n * (mode & 127) + 7) // 8 + (count * (n - 1).bit_length() + 7) // 8
    elif 65 <= flag <= 127:
        check(start < len(data), "missing restart count")
        size = 1 + RESTART.size * data[start] + (count * (flag - 65) + 7) // 8
    else:
        check(flag <= 192, "invalid lane")
        size = ((flag & 127) * count + 7) // 8
    check(start + size <= len(data), "short lane")
    return size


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


def read(data, count, last, osp):
    """Rebase an arbitrary unaligned OSP bitstream and decode both subject lanes."""
    check(len(data) >= 36 and data[24] in (FIRST, LAST), "bad endpoint header")
    predicate, obj, _ = last
    offset, base, crc, end, flag, skip, resets = PIECE.unpack_from(data)
    obj_flag, local_flag, hits = data[25:28]
    span = end + 1
    check(0 < hits < count <= BLOCK and hits <= span and skip + span <= BLOCK
          and (skip + span == BLOCK if data[24] == FIRST else skip == 0), "bad endpoint bounds")
    gap = 65 <= flag <= 127
    check(flag <= 192 and (gap or not resets) and (osp.adaptive or not gap), "invalid source codec")
    bits = flag - 65 if gap else flag & 127
    shift = skip * bits % 8
    size = (span * bits + shift + 7) // 8
    raw = osp.data[offset:offset + size]
    check(len(raw) == size and crc32c(raw) == crc, "bad endpoint checksum")
    values = (int.from_bytes(raw, "little") >> shift) & ((1 << (span * bits)) - 1)
    cursor = 36
    packed = HEADER.pack(predicate, obj, base, 0, 0, flag)
    if gap:
        values &= ~((1 << bits) - 1)
        width = RESTART.size * resets
        packed += bytes([resets]) + data[cursor:cursor + width]
        cursor += width
    packed += values.to_bytes((span * bits + 7) // 8, "little")
    subjects = [s for _, _, s in decode(packed, span, osp.adaptive)]
    if hits < span:
        width = (span + 7) // 8
        mask = int.from_bytes(data[cursor:cursor + width], "little")
        cursor += width
        check(cursor <= len(data) and mask.bit_count() == hits and mask.bit_length() <= span
              and mask & (1 if data[24] == FIRST else 1 << end), "bad endpoint selection")
        subjects = [v for i, v in enumerate(subjects) if mask >> i & 1]
    if obj_flag:
        check(cursor + 8 <= len(data), "missing object base")
        base, = struct.unpack_from("<Q", data, cursor)
        cursor += 8
        width = lane_size(data, cursor, obj_flag, count)
        packed = HEADER.pack(predicate, base, 1, 0, obj_flag, 0) + data[cursor:cursor + width]
        objects = [o for _, o, _ in decode(packed, count, osp.adaptive)]
        cursor += width
    else:
        objects = [obj] * count
    local_base, = struct.unpack_from("<Q", data, 28)
    packed = HEADER.pack(predicate, obj, local_base, 0, 0, local_flag) + data[cursor:]
    local = [s for _, _, s in decode(packed, count - hits, osp.adaptive)]
    combined = subjects + local if data[24] == FIRST else local + subjects
    rows = [(predicate, o, s) for o, s in zip(objects, combined, strict=True)]
    check(rows[-1] == last and all(a < b for a, b in zip(rows, rows[1:])), "endpoint order drift")
    return rows
