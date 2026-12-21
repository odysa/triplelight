"""Independent wire fixtures for the V5, adaptive and projected POS readers."""
import hashlib
from pathlib import Path
import struct
import tempfile
import unittest

if __package__:
    from . import verify_frames as frames
else:
    import verify_frames as frames


def write_index(path, magic, n, records):
    header = struct.pack("<8sQQ", magic, n, 256)
    body = bytearray()
    directory = bytearray()
    for logical, last, payload in records:
        body.extend(payload)
        length = len(payload) + ((logical << 32) if magic.startswith(b"RDFPOS") else 0)
        directory.extend(struct.pack("<QQQIQ", *last, frames.crc32c(payload), length))
    path.write_bytes(header + body + directory + hashlib.sha256(header + directory).digest())


class FrameReaderTests(unittest.TestCase):
    def test_crc32c_and_noncanonical_lanes(self):
        self.assertEqual(frames.crc32c(b"123456789"), 0xE3069283)
        header = struct.pack("<QQQBBB", 1, 2, 3, 0, 0, 193)
        codes = bytes([3, 2, 0x24, 0x24])
        self.assertEqual(frames.decode(header + codes, 4, True), [(1, 2, x) for x in (3, 4, 5, 3)])
        for data, mode in [(header + codes, False), (header + codes[:-1], True),
                           (header + codes + b"\0", True), (header + codes[:-1] + b"\x34", True)]:
            with self.assertRaises(ValueError):
                frames.decode(data, 4, mode)

    def test_gap_restarts_and_padding(self):
        header = struct.pack("<QQQBBB", 5, 7, 9, 0, 0, 66)
        data = header + struct.pack("<BBQB", 1, 2, 2, 0b1010)
        self.assertEqual(frames.decode(data, 4, True), [(5, 7, x) for x in (9, 10, 2, 3)])
        for bit in (1, 4, 128):
            with self.assertRaises(ValueError):
                frames.decode(data[:-1] + bytes([data[-1] | bit]), 4, True)

    def test_strata_cover_no_block_twice_and_clip_oversize_windows(self):
        for blocks in (0, 1, 2, 5, 35, 128):
            for samples in (1, 3, 4, 8):
                result = list(frames.windows(blocks, None, samples, 3, 44))
                self.assertEqual(result, list(frames.windows(blocks, None, samples, 3, 44)))
                logical = [i for window in result for i in window]
                self.assertEqual(logical, sorted(set(logical)))
                self.assertEqual(len(logical), min(3 * samples, blocks))
                self.assertTrue(all(i < blocks for i in logical))

    def test_interrupted_single_frame_projection(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            projected = root / "shared"
            projected.mkdir()
            # Selecting one predicate from 1,2,1 gives subjects 1 and 3.
            # The two-byte suffix encodes two-bit subject offsets
            # and one-bit predicate offsets on separate byte boundaries.
            osp = struct.pack("<QQQBBB", 2, 1, 1, 0, 2, 1) + bytes([0x24, 0x02])
            write_index(projected / "osp", b"RDFIDX05", 3, [(0, (2, 3, 1), osp)])
            ref = struct.pack("<QBBHIHIH", 24, 0, 2, len(osp), frames.crc32c(osp), 0, 0, 3)
            write_index(projected / "pos", b"RDFPOS03", 3, [(0, (1, 2, 3), ref)])
            with frames.ExitStack() as stack:
                index = frames.Index(projected / "pos", stack)
                self.assertEqual(index.project(ref, 2), [(1, 2, 1), (1, 2, 3)])
                for count in [1, 3]:
                    with self.assertRaises(ValueError):
                        index.project(ref, count)
                with self.assertRaises(ValueError):
                    index.project(ref[:-2] + b"\2\0", 1)

    def test_sliced_span_selection_tracks_the_source_predicate(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            osp = struct.pack("<QQQBBB", 2, 1, 1, 0, 2, 1) + bytes([0x24, 0x02])
            write_index(root / "osp", b"RDFIDX05", 3, [(0, (2, 3, 1), osp)])
            piece = struct.pack("<QQIBBBB", 51, 1, frames.crc32c(b"\x24"), 2, 2, 0, 0)
            payload = piece + bytes([253, 0, 1, 0b101])
            write_index(root / "pos", b"RDFPOS07", 3, [(0, (1, 2, 3), payload)])
            with frames.ExitStack() as stack:
                index = frames.Index(root / "pos", stack)
                self.assertEqual(index.splice(payload, 2, (1, 2, 3)), [(1, 2, 1), (1, 2, 3)])
                for bad in (0, 3, 6, 7, 133):
                    with self.assertRaisesRegex(ValueError, "selection"):
                        index.splice(payload[:-1] + bytes([bad]), 2, (1, 2, 3))

    def test_sliced_merge_charges_the_gap_once(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            projected = root / "shared"
            projected.mkdir()
            # 256 selections from the first donor's tail and one row in the
            # second. The two other subjects have predicate 2.
            first = struct.pack("<QQQBBB", 1, 2, 2, 0, 0, 8) + bytes(range(256))
            tail = struct.pack("<QQQBBB", 2, 2, 1, 0, 0, 9) + struct.pack("<I", 257 << 9)[:3]
            write_index(root / "pos", b"RDFIDX05", 258,
                        [(0, (1, 2, 257), first), (1, (2, 2, 258), tail)])
            head = struct.pack("<QQQBBB", 2, 1, 1, 0, 8, 1) + bytes(range(256)) + b"\1" + bytes(31)
            end = struct.pack("<QQQBBB", 2, 257, 1, 0, 1, 1) + b"\2\2"
            write_index(projected / "osp", b"RDFIDX05", 258,
                        [(0, (2, 256, 1), head), (1, (2, 258, 2), end)])
            source = struct.pack("<QQIBBBB", 52, 1, frames.crc32c(head[28:283]), 254, 8, 1, 0)
            second = struct.pack("<QQIBBBB", 24 + len(head) + 27, 257, frames.crc32c(b"\2"), 0, 1, 0, 0)
            for marker, gap, merged in [(253, 0, 0), (253, 58, 0), (253, 59, 1), (252, 0, 1)]:
                wire = b"RDFPOS09" if marker == 252 else b"RDFPOS07"
                data = source + bytes([marker, 0, 2]) + second
                write_index(projected / "pos", wire, 258, [(0, (1, 2, 257), data), (1, (2, 2, 258), tail)])
                result = frames.compare(root, projected, "pos", dict(prefix=None, samples=None, width=1, seed=44))
                self.assertEqual(result["checked_rows"], 258)
                self.assertEqual(frames.pos_requests(projected / "pos", gap), dict(
                    frames=2, pos_bytes=len(data) + len(tail), osp_calls=2 - merged, gap=gap,
                    osp_bytes=256 + 59 * merged, merged=merged))

    def test_two_part_projection_in_reverse_physical_order(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            baseline, projected = root / "v5", root / "shared"
            baseline.mkdir()
            projected.mkdir()
            first = struct.pack("<QQQBBB", 1, 2, 2, 0, 0, 8) + bytes(range(256))
            tail = struct.pack("<QQQBBB", 2, 2, 1, 0, 0, 0)
            write_index(baseline / "pos", b"RDFIDX05", 257,
                        [(0, (1, 2, 257), first), (1, (2, 2, 1), tail)])
            # OSP starts with (2,1,2), then the 256 projected tuples.
            for adaptive in (False, True):
                width = 66 if adaptive else 8
                subjects = (b"\0\xfe" + b"\xff" * 31) if adaptive else bytes(range(256))
                head = struct.pack("<QQQBBB", 2, 1, 1, 0, width, 1) + subjects + b"\1" + bytes(31)
                end = struct.pack("<QQQBBB", 2, 257, 1, 0, 0, 0)
                write_index(projected / "osp", b"RDFIDX06" if adaptive else b"RDFIDX05", 257,
                            [(0, (2, 256, 1), head), (1, (2, 257, 1), end)])
                ref = struct.pack("<QBBHIHI", 24, 1, 0, len(head), frames.crc32c(head),
                                  len(end), frames.crc32c(end))
                write_index(projected / "pos", b"RDFPOS02" if adaptive else b"RDFPOS01", 257,
                            [(1, (2, 2, 1), tail), (0, (1, 2, 257), ref)])
                selection = dict(prefix=None, samples=None, width=1, seed=44)
                result = frames.compare(baseline, projected, "pos", selection)
                self.assertTrue(result["full"])
                self.assertEqual(result["checked_rows"], 257)
                # The first selected gap is based at subject 2. A FOR
                # slice retains the original base and skips one byte.
                first_body = head[28:60] if adaptive else head[28:283]
                piece = struct.pack("<QQIBBBB", 52, 2 if adaptive else 1, frames.crc32c(first_body),
                                    254, width, 1, 0)
                second = struct.pack("<QQIBBBB", 24 + len(head) + 27, 257, 0, 0, 0, 0, 0)
                sliced = piece + bytes([253, 0, 2]) + second
                write_index(projected / "pos", b"RDFPOS08" if adaptive else b"RDFPOS07", 257,
                            [(0, (1, 2, 257), sliced), (1, (2, 2, 1), tail)])
                self.assertEqual(frames.compare(baseline, projected, "pos", selection)["checked_rows"], 257)
                with frames.ExitStack() as stack:
                    index = frames.Index(projected / "pos", stack)
                    for at in (0, 8, 16, 20, 21, 22, 23, 26, 27, 35, 43, 47, 48, 49, 50):
                        damaged = bytearray(sliced)
                        damaged[at] ^= 1
                        with self.assertRaises(ValueError):
                            index.splice(bytes(damaged), 256, (1, 2, 257))
                merged = piece + bytes([252, 0, 2]) + second
                for magic, error in [(b"RDFPOS08" if adaptive else b"RDFPOS07", "invalid merged slice"),
                                     (b"RDFPOS10" if adaptive else b"RDFPOS09", "invalid merged interval")]:
                    # The trailing zero-width subject lane performs no second read.
                    write_index(projected / "pos", magic, 257,
                                [(0, (1, 2, 257), merged), (1, (2, 2, 1), tail)])
                    with self.assertRaisesRegex(ValueError, error):
                        frames.compare(baseline, projected, "pos", selection)
                # The same logical frame can keep the final subject inline
                # or borrow only that subject from the short final donor.
                prefix = struct.pack("<QQQBBB", 1, 2, 257, 254, 0, 0)
                prefix += struct.pack("<QBBHIB", 24, 1, 255, len(head), frames.crc32c(head), 255)
                suffix = struct.pack("<QQQBBB", 1, 2, 2, 255, 0, 8) + bytes(range(255))
                suffix += struct.pack("<QBBHIB", 24 + len(head), 0, 0, len(end), frames.crc32c(end), 1)
                for data in (prefix, suffix):
                    write_index(projected / "pos", b"RDFPOS06" if adaptive else b"RDFPOS05", 257,
                                [(0, (1, 2, 257), data), (1, (2, 2, 1), tail)])
                    self.assertEqual(frames.compare(baseline, projected, "pos", selection)["checked_rows"], 257)
                    with frames.ExitStack() as stack:
                        index = frames.Index(projected / "pos", stack)
                        for j in (-17, -9, -8, -7, -4, -1):
                            damaged = bytearray(data)
                            damaged[j] ^= 1
                            with self.assertRaises(ValueError):
                                index.combine(bytes(damaged), 256)
                write_index(projected / "pos", b"RDFPOS02" if adaptive else b"RDFPOS01", 257,
                            [(1, (2, 2, 1), tail), (0, (1, 2, 257), ref)])
                with (projected / "osp").open("r+b") as source:
                    source.seek(24 + len(head) - 32)
                    source.write(b"\0")
                with self.assertRaisesRegex(ValueError, "checksum"):
                    frames.compare(baseline, projected, "pos", selection)
                selection["prefix"] = 1
                result = frames.compare(baseline, baseline, "pos", selection)
                self.assertFalse(result["full"])
                self.assertEqual(result["checked_rows"], 256)
