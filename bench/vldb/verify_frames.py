#!/usr/bin/env python3
"""Compare two four- or six-order stores with an independent Python frame reader.

Validate entire directories and the exact term dictionary. Under sampling, only
selected frames and their OSP dependencies are decoded and CRC checked.
"""

import argparse
from array import array
from bisect import bisect_left
from contextlib import ExitStack
import hashlib
import json
import mmap
from pathlib import Path
import struct
import sys

HEADER = struct.Struct("<8sQQ")
DIRECTORY = struct.Struct("<QQQIQ")
REFERENCE = struct.Struct("<QBBHIHI")
PARTIAL = struct.Struct("<QBBHIB")
PIECE = struct.Struct("<QQIBBBB")
ROW = struct.Struct("<QQQ")
MASK = (1 << 64) - 1
BLOCK = 256
ORDERS = ("spo", "osp", "pos", "pso", "sop", "ops")


def check(condition, message):
    if not condition:
        raise ValueError(message)


def crc_entry(value):
    for _ in range(8):
        value = (value >> 1) ^ (0x82F63B78 if value & 1 else 0)
    return value


CRC_TABLE = tuple(map(crc_entry, range(256)))


def crc32c(data):
    crc = 0xFFFFFFFF
    for byte in data:
        crc = CRC_TABLE[(byte ^ crc) & 255] ^ (crc >> 8)
    return crc ^ 0xFFFFFFFF


def decode(data, count, adaptive):
    """Read consecutive little-endian bit streams as arbitrary-width integers."""
    check(0 < count <= BLOCK and 27 <= len(data) <= 27 + BLOCK * 24, "bad frame dimensions")
    cursor = 27

    def take(n):
        nonlocal cursor
        cursor += n
        check(cursor <= len(data), "short frame")
        return data[cursor - n:cursor]

    def packed(n, width):
        check(0 <= width <= 64, "invalid packed width")
        if width == 0:
            return [0] * n
        bits = int.from_bytes(take((n * width + 7) // 8), "little")
        check(bits.bit_length() <= n * width, "nonzero packed padding")
        mask = (1 << width) - 1
        return [(bits >> bit) & mask for bit in range(0, width * n, width)]

    def offsets(n, base, flag):
        values = [base + v for v in packed(n, flag & 127)]
        check(max(values) <= MASK, "offset overflow")
        if flag & 128:
            values = [(x >> 4) | ((x & 15) << 60) for x in values]
        return values

    def gaps(base, width, resets):
        values = packed(count, width)
        check(values[0] == 0, "nonzero initial gap")
        for i, delta in enumerate(values):
            if i in resets:
                check(delta == 0, "nonzero gap at restart")
                base = resets[i]
            base += delta
            values[i] = base
        return values

    lanes = []
    for col, base in enumerate(ROW.unpack_from(data)):
        flag = data[24 + col]
        if adaptive and 65 <= flag <= 127:
            resets = {}
            prev = 0
            for _ in range(take(1)[0]):
                pos, value = struct.unpack("<BQ", take(9))
                check(prev < pos < count, "invalid restart position")
                resets[pos] = value
                prev = pos
            lane = gaps(base, flag - 65, resets)
        elif adaptive and flag == 193 and col:
            n, mode = take(2)
            check(2 <= n <= 128 and n < count and 1 <= (mode & 127) <= 64, "bad dictionary")
            symbols = offsets(n, base, mode)
            check(len(set(symbols)) == n, "duplicate dictionary symbol")
            codes = packed(count, (n - 1).bit_length())
            check(list(dict.fromkeys(codes)) == list(range(n)), "bad first-occurrence codes")
            lane = [symbols[code] for code in codes]
        elif col:
            lane = offsets(count, base, flag)
        else:
            lane = gaps(base, flag, {})
        check(0 < min(lane) and max(lane) <= MASK, "zero or overflowing ID")
        lanes.append(lane)
    check(cursor == len(data), "trailing data")
    return list(zip(*lanes))


class Index:
    """Map physical payloads to logical blocks with compact offset arrays."""

    def __init__(self, path, stack):
        self.path = path
        self.stack = stack
        self.osp = None
        with path.open("rb") as source:
            data = self.data = stack.enter_context(mmap.mmap(source.fileno(), 0, access=mmap.ACCESS_READ))
        self.magic, self.count, width = HEADER.unpack_from(data)
        self.capped = self.magic in (b"RDFPOS09", b"RDFPOS10")
        self.sliced = self.capped or self.magic in (b"RDFPOS07", b"RDFPOS08")
        self.partial = self.sliced or self.magic in (b"RDFPOS05", b"RDFPOS06")
        self.filtered = self.partial or self.magic in (b"RDFPOS03", b"RDFPOS04")
        self.projected = self.filtered or self.magic in (b"RDFPOS01", b"RDFPOS02")
        self.adaptive = self.magic in (b"RDFIDX06", b"RDFPOS02", b"RDFPOS04", b"RDFPOS06", b"RDFPOS08", b"RDFPOS10")
        check(width == BLOCK and (self.magic in (b"RDFIDX05", b"RDFIDX06")
              or (self.projected and path.name == "pos")), f"{path} unsupported format")
        n = self.blocks = (self.count + BLOCK - 1) // BLOCK
        start = self.start = len(data) - 32 - n * DIRECTORY.size
        check(start >= HEADER.size, f"{path} truncated index")
        checksum = hashlib.sha256(data[:HEADER.size])
        with memoryview(data)[start:-32] as directory:
            checksum.update(directory)
        check(checksum.digest() == data[-32:], f"{path} directory checksum mismatch")
        self.identity = checksum.hexdigest()
        self.offsets = array("Q", [0]) * n
        self.slots = array("I", [0]) * n if self.projected else range(n)
        cursor = HEADER.size
        for physical in range(n):
            raw = struct.unpack_from("<Q", data, start + physical * DIRECTORY.size + 28)[0]
            if self.projected:
                logical = raw >> 32
                length = raw & 0xFFFFFFFF
                check(logical < n and not self.offsets[logical], "invalid directory permutation")
                self.slots[logical] = physical
            else:
                logical = physical
                length = raw
            check(27 <= length <= 27 + BLOCK * 24 or (self.projected and length == REFERENCE.size)
                  or (self.filtered and length == REFERENCE.size + 2), "invalid block length")
            self.offsets[logical] = cursor
            cursor += length
        check(cursor == start, f"{path} payload length mismatch")
        prev = (0, 0, 0)
        for i in range(n):
            last = self.entry(i)[:3]
            check(all(last) and last > prev, "invalid directory key")
            prev = last

    def entry(self, i):
        return DIRECTORY.unpack_from(self.data, self.start + DIRECTORY.size * self.slots[i])

    def open_source(self):
        # An offline candidate can be checked against an explicitly
        # opened OSP index before any one POS representation is chosen.
        if self.path.name == "osp":
            return self
        if self.osp is None:
            self.osp = Index(self.path.with_name("osp"), self.stack)
            check(self.osp.count == self.count and self.osp.adaptive == self.adaptive, "wrong OSP version")
        return self.osp

    def source(self, offset):
        osp = self.open_source()
        first = bisect_left(osp.offsets, offset)
        check(first < osp.blocks and osp.offsets[first] == offset, "not an OSP frame boundary")
        return osp, first

    def project(self, payload, count):
        offset, skip, last, length1, crc1, length2, crc2 = REFERENCE.unpack_from(payload)
        span = count
        if len(payload) > REFERENCE.size:
            span = struct.unpack_from("<H", payload, REFERENCE.size)[0]
            check(count < span <= 2 * BLOCK - skip, "bad filtered span")
        osp, first = self.source(offset)
        parts = [(length1, crc1)]
        if skip + span > BLOCK:
            parts.append((length2, crc2))
        else:
            check((length2, crc2) == (0, 0), "unused OSP reference")
        rows = []
        for i, (length, crc) in enumerate(parts, first):
            check(i < osp.blocks and osp.entry(i)[3:] == (crc, length), "OSP descriptor mismatch")
            block = osp.read(i)
            rows.extend(block)
        check(len(block) == last + 1 and skip + span <= len(rows), "wrong OSP reference span")
        selection = rows[skip:skip + span]
        if span != count:
            predicate = selection[0][2]
            check(predicate == selection[-1][2], "wrong filtered span endpoint")
            selection = [r for r in selection if r[2] == predicate]
            check(len(selection) == count, "wrong filtered cardinality")
        return [(p, o, s) for o, s, p in selection]

    def combine(self, payload, count):
        check(len(payload) >= 27 + PARTIAL.size, "partial frame too short")
        offset, cut, last, size, crc, hits = PARTIAL.unpack_from(payload, len(payload) - PARTIAL.size)
        prefix = payload[24] == 254
        check(0 < hits < count and cut <= last and (not prefix or last == BLOCK - 1), "bad partial cut")
        osp, i = self.source(offset)
        check(osp.entry(i)[3:] == (crc, size), "partial OSP descriptor mismatch")
        source = osp.read(i)
        check(len(source) == last + 1, "partial OSP count mismatch")
        local = decode(payload[:24] + bytes(1) + payload[25:-PARTIAL.size], count - hits, self.adaptive)
        predicate = local[0][0]
        check(source[cut][2] == predicate, "partial endpoint mismatch")
        selected = source[cut:] if prefix else source[:cut + 1]
        borrowed = [(p, o, s) for o, s, p in selected if p == predicate]
        check(len(borrowed) == hits, "wrong partial cardinality")
        return borrowed + local if prefix else local + borrowed

    def splice(self, payload, count, last):
        """Verify selection against original complete OSP rows and exact packed coordinates."""
        osp = self.open_source()
        check(payload[26] in (1, 2), "invalid number of slices")
        pieces = [PIECE.unpack_from(payload)]
        cursor = 27
        if payload[26] == 2:
            pieces.append(PIECE.unpack_from(payload, cursor))
            cursor += PIECE.size
        source = []
        extents = []
        previous = None
        for index, (offset, base, crc, end, flag, skip, resets) in enumerate(pieces):
            # A zero-width subject lane may end at the next frame boundary.
            frame = bisect_left(osp.offsets, offset) - 1
            check(0 <= frame < osp.blocks and (previous is None or previous + 1 == frame),
                  "nonconsecutive OSP slices")
            previous = frame
            rows = osp.read(frame)
            stop = skip + end + 1
            check(stop <= len(rows) and (index == 0 or skip == 0)
                  and (index + 1 == len(pieces) or stop == BLOCK), "bad slice bounds")
            begin = osp.offsets[frame]
            data = osp.data[begin:begin + osp.entry(frame)[4]]
            check(flag == data[25] and flag <= 192, "invalid subject encoding")
            pos = 27
            for lane in data[24:26]:
                entries = []
                if 65 <= lane <= 127:
                    bits = lane - 65
                    restart_count = data[pos]
                    pos += 1
                    for _ in range(restart_count):
                        entries.append(struct.unpack_from("<BQ", data, pos))
                        pos += 9
                else:
                    bits = lane & 127
                    check(bits <= 64, "unsupported source encoding")
                start = pos
                pos += (bits * len(rows) + 7) // 8
            check(begin + start + skip * bits // 8 == offset, "incorrect OSP slice offset")
            raw = data[start + skip * bits // 8:start + (stop * bits + 7) // 8]
            extents.append((offset, offset + len(raw)))
            check(crc32c(raw) == crc, "slice CRC mismatch")
            expected_base = rows[skip][1] if 65 <= flag <= 127 else ROW.unpack_from(data)[1]
            check(base == expected_base, "slice base mismatch")
            expected = b"".join(struct.pack("<BQ", at - skip, value) for at, value in entries
                                if skip < at < stop)
            check(len(expected) == 9 * resets and payload[cursor:cursor + len(expected)] == expected,
                  "slice restart mismatch")
            cursor += len(expected)
            source.extend(rows[skip:stop])
        if payload[24] == 252:
            check(self.capped and len(extents) == 2, "invalid merged slice")
            (a, b), (c, d) = extents
            check(a < b <= c < d and d - a <= 2 * (27 + BLOCK * 24), "invalid merged interval")
        else:
            check(payload[24] == 253, "invalid slice marker")
        predicate = last[0]
        check(len(source) >= count and source[0][2] == source[-1][2] == predicate, "bad slice endpoints")
        if len(source) > count:
            size = (len(source) + 7) // 8
            mask = sum(1 << i for i, row in enumerate(source) if row[2] == predicate)
            check(mask.to_bytes(size, "little") == payload[cursor:cursor + size], "bad slice selection")
            cursor += size
        rows = [(p, o, s) for o, s, p in source if p == predicate]
        check(len(rows) == count, "wrong slice count")
        if payload[25]:
            check(payload[25] <= 192, "bad object lane")
            base, = struct.unpack_from("<Q", payload, cursor)
            local = struct.pack("<QQQBBB", predicate, base, 1, 0, payload[25], 0)
            objects = [r[1] for r in decode(local + payload[cursor + 8:], count, self.adaptive)]
        else:
            check(cursor == len(payload), "unexpected inline object bytes")
            objects = [last[1]] * count
        check([r[1] for r in rows] == objects, "object selection differs from OSP")
        return rows

    def read(self, i):
        entry = self.entry(i)
        length = entry[4] & 0xFFFFFFFF
        offset = self.offsets[i]
        payload = self.data[offset:offset + length]
        check(crc32c(payload) == entry[3], f"{self.path} block {i} checksum mismatch")
        count = min(BLOCK, self.count - i * BLOCK)
        if self.projected and length < 27:
            rows = self.project(payload, count)
        elif self.partial and payload[24] in (254, 255):
            rows = self.combine(payload, count)
        elif self.sliced and payload[24] in (252, 253):
            rows = self.splice(payload, count, entry[:3])
        else:
            rows = decode(payload, count, self.adaptive)
        prev = self.entry(i - 1)[:3] if i else (0, 0, 0)
        check(rows[-1] == entry[:3] and rows[0] > prev and all(a < b for a, b in zip(rows, rows[1:])),
              f"{self.path} block {i} order mismatch")
        return rows


def slice_range(piece):
    offset, _, _, last, flag, skip, _ = piece
    bits = flag - 65 if 65 <= flag <= 127 else flag & 127
    check(flag <= 192 and skip + last < BLOCK, "invalid subject lane")
    return offset, (bits * (skip + last + 1) + 7) // 8 - bits * skip // 8


def pos_requests(path, gap):
    """Count application requests for one miss per frame, excluding directory reads.

    This inspects all descriptors after timing. Native verify covers payload CRCs
    and sampled independent row checks still follow the selected rank windows.
    """
    with ExitStack() as stack:
        index = Index(path, stack)
        check(index.sliced and gap >= 0 and (not index.capped or gap == 0), "incorrect POS request policy")
        calls = source = merged = 0
        for i, start in enumerate(index.offsets):
            size = index.entry(i)[4] & 0xFFFFFFFF
            data = index.data
            if size < 27:
                whole = REFERENCE.unpack_from(data, start)
                calls += 1
                source += whole[3] + whole[5]
                continue
            marker = data[start + 24]
            if marker in (254, 255):
                calls += 1
                source += PARTIAL.unpack_from(data, start + size - PARTIAL.size)[3]
            elif marker in (252, 253):
                n = data[start + 26]
                check(n in (1, 2) and size >= 27 + (n - 1) * PIECE.size, "bad slice count")
                ranges = [slice_range(PIECE.unpack_from(data, start))]
                if n == 2:
                    ranges.append(slice_range(PIECE.unpack_from(data, start + 27)))
                reads = [length for _, length in ranges if length]
                calls += len(reads)
                source += sum(reads)
                if marker == 252:
                    check(index.capped and len(reads) == 2, "invalid mandatory merge")
                if len(reads) == 2:
                    (left, a), (right, b) = ranges
                    extra = right - left - a
                    check(extra >= 0 and right + b - left <= 2 * (27 + BLOCK * 24), "invalid slice ranges")
                    if marker == 252 or (gap and extra <= gap):
                        calls -= 1
                        source += extra
                        merged += 1
        return dict(frames=index.blocks, pos_bytes=index.start - HEADER.size, osp_calls=calls,
                    osp_bytes=source, merged=merged, gap=gap)


def windows(blocks, prefix, samples, width, seed):
    """Stratify by logical rank. Clip oversized windows to disjoint strata."""
    if not samples:
        yield range(blocks if prefix is None else min(prefix, blocks))
        return
    n = min(samples, blocks)
    for i in range(n):
        lo, hi = blocks * i // n, blocks * (i + 1) // n
        size = min(width, hi - lo)
        draw = hashlib.sha256(f"{seed}/{i}".encode()).digest()
        start = lo + int.from_bytes(draw[:8], "little") % (1 + hi - lo - size)
        yield range(start, start + size)


def compare(a, b, order, selection):
    with ExitStack() as stack:
        left, right = (Index(path / order, stack) for path in (a, b))
        check(left.count == right.count, f"{order} row counts differ")
        total = compared = 0
        digest = hashlib.sha256()
        for window in windows(left.blocks, **selection):
            for i in window:
                expected = left.read(i)
                actual = right.read(i)
                if expected != actual:
                    row = next(j for j, pair in enumerate(zip(expected, actual)) if pair[0] != pair[1])
                    raise ValueError(f"{order} row {i * BLOCK + row} differs {expected[row]} vs {actual[row]}")
                digest.update(struct.pack("<Q", i))
                digest.update(b"".join(ROW.pack(*row) for row in expected))
                total += len(expected)
                compared += 1
        return dict(order=order, rows=left.count, checked_rows=total, checked_blocks=compared,
                    full=compared == left.blocks, checked_sha256=digest.hexdigest(),
                    identities=[left.identity, right.identity],
                    formats=[left.magic.decode(), right.magic.decode()])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("--orders", nargs="+", choices=ORDERS, default=ORDERS[:4])
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--prefix-blocks", type=int)
    mode.add_argument("--sample-windows", type=int)
    parser.add_argument("--window-blocks", type=int, default=1)
    parser.add_argument("--seed", type=int, default=44)
    parser.add_argument("--ids-only", action="store_true", help="skip dictionary byte equality")
    args = parser.parse_args()
    if any(n is not None and n < 1 for n in (args.prefix_blocks, args.sample_windows, args.window_blocks)):
        parser.error("block and window counts must be positive")
    selection = dict(prefix=args.prefix_blocks, samples=args.sample_windows, width=args.window_blocks,
                     seed=args.seed)
    result = dict(status="failed", selection=selection, dictionary_sha256=None, comparisons=[])
    try:
        if not args.ids_only:
            for root in (args.baseline, args.candidate):
                with (root / "dictionary.unified").open("rb") as source:
                    digest = hashlib.file_digest(source, "sha256").hexdigest()
                check(result["dictionary_sha256"] in (None, digest), "term dictionaries differ")
                result["dictionary_sha256"] = digest
        for order in args.orders:
            record = compare(args.baseline, args.candidate, order, selection)
            if result["comparisons"]:
                check(result["comparisons"][0]["rows"] == record["rows"], "order counts differ")
            result["comparisons"].append(record)
        result["status"] = "ok"
    except (ValueError, OSError, struct.error) as error:
        result["error"] = str(error)
    print(json.dumps(result, indent=2))
    return int(result["status"] != "ok")


if __name__ == "__main__":
    sys.exit(main())
