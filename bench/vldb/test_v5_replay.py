"""Fixtures for the original/candidate V5 probe's independent input file."""

from pathlib import Path
import struct
import tempfile
import unittest

if __package__:
    from .test_verify_frames import write_index
    from .v5_replay import extract, positions
else:
    from test_verify_frames import write_index
    from v5_replay import extract, positions


class V5ReplayTests(unittest.TestCase):
    def test_stratified_positions(self):
        self.assertEqual(list(positions(5, 10)), list(range(5)))
        ids = list(positions(10_000_100, 1024))
        self.assertEqual(len(ids), 1024)
        self.assertEqual(sorted(set(ids)), ids)
        for i, block in enumerate(ids):
            self.assertTrue(i * 10_000_100 // 1024 <= block < (i + 1) * 10_000_100 // 1024)

    def test_full_v5_frames_only(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "spo"
            output = path.with_name("probe")
            frame = struct.pack("<QQQBBB", 1, 2, 3, 0, 0, 8) + bytes(range(256))
            last = struct.pack("<QQQBBB", 2, 3, 4, 0, 0, 0)
            records = [(0, (1, 2, 258), frame), (1, (2, 3, 4), last)]
            write_index(path, b"RDFIDX05", 257, records)
            identity = extract(path, output, 1024)
            self.assertEqual(identity, path.read_bytes()[-32:].hex())
            expected = b"".join(struct.pack("<QQQ", 1, 2, 3 + i) for i in range(256))
            self.assertEqual(output.read_bytes(), struct.pack("<II", 1, len(frame)) + frame + expected)
            write_index(path, b"RDFIDX06", 257, records)
            with self.assertRaises(ValueError):
                extract(path, output, 1024)
