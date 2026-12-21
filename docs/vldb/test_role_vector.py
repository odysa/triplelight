"""Check movement totals independently of the predicted slot model."""

import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest

from .role_vector import PACKET, compile_profiler, verify


class VectorPrices(unittest.TestCase):
    def test_motion(self):
        with TemporaryDirectory() as tmp:
            binary = Path(tmp) / "tests"
            compile_profiler(binary, tests=True)
            subprocess.run([binary], check=True)

    def test_grid(self):
        totals = verify(json.loads(PACKET.read_bytes()))
        for family, cases in (("panels", 156), ("stress", 48), ("aliases", 48)):
            self.assertEqual(len(totals[family]), 6)
            for summary in totals[family].values():
                self.assertEqual(summary["cases"], cases)


if __name__ == "__main__":
    unittest.main()
