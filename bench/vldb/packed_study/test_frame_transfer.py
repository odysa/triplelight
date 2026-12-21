"""Independently reconstruct all journal statistics and reject malformed streams."""
import gzip
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from check_output import RESULTS
from frame_transfer import authenticate, reconstruct
from pos_stream import CONTROLS


class Transfer(unittest.TestCase):
    def test_every_record(self):
        total = checked = 0
        for name in CONTROLS:
            root = RESULTS/"vldb-pos-journal-v1"/name
            receipt = root/"receipt.json"
            rows = json.loads(receipt.read_bytes())["snapshot"]["rows"]
            report = reconstruct(root/"frames.gz", rows)
            authenticate(report, receipt)
            total += sum(report["masks"].values())
            checked += len(report["records"])
            self.assertEqual(report["journal"]["raw"]["bytes"], 8*((rows+255)//256))
        self.assertEqual((total, checked), (17696, 438))

    def test_exact_inflation_and_high_bits(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/"frames.gz"
            base = 27 << 23
            encode = lambda values: b"".join(x.to_bytes(8, "little") for x in values)
            valid = encode([base+1, base])
            path.write_bytes(gzip.compress(valid))
            self.assertEqual(reconstruct(path, 257)["distinct_placements"], 1)
            for sample in (
                valid[:-1], valid+b"!", encode([base, base]), encode([base, base+2]),
                encode([base | (1 << 44), base+1]), encode([base, base+1+(1 << 36)]),
                encode([base | (1 << 59), base+1]), encode([base | (5 << 45), base+1]),
                encode([base, (52 << 23)+1]),
            ):
                path.write_bytes(gzip.compress(sample))
                with self.assertRaises(ValueError):
                    reconstruct(path, 257)
            path.write_bytes(gzip.compress(valid)[:-4])
            with self.assertRaises((EOFError, OSError)):
                reconstruct(path, 257)
            with self.assertRaises(ValueError):
                reconstruct(path, 1 << 40)
