"""The physical trace must explain both logical proofs and the fallback decision."""
import gzip
import json
from pathlib import Path
import unittest

from . import bridge


class PhysicalControl(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.truths, cls.signature = bridge.inputs()
        cls.folder = Path(__file__).resolve().parents[3] / "results/crj-guard-shared"
        cls.raw = gzip.decompress((cls.folder / "seeks.txt.gz").read_bytes())

    def test_exact_physical_replay(self):
        result = bridge.verify(self.truths, self.signature, self.raw)
        self.assertEqual(json.loads((self.folder / "summary.json").read_bytes()), result)
        self.assertEqual(result["maximum"], 32)
        self.assertEqual(len(result["misses"]), 10)
        self.assertEqual(sum(row["feasible"] for row in result["misses"]), 8)
        for key, count in (("calls", 5351), ("groups", 1058), ("frames_skipped", 1002),
                           ("discarded_proofs", 76), ("certified_groups", 602), ("possible_groups", 610)):
            self.assertEqual(result["total"][key], count)

    def test_corrupt_decision_or_physical_seek_fails(self):
        first, rest = self.raw.split(b"\n", 1)
        for i in range(len(first.split())):
            values = list(map(int, first.split()))
            values[i] += 1
            if i == 1:
                values[i] %= 2
            mutated = (" ".join(map(str, values)) + "\n").encode() + rest
            with self.subTest(field=i), self.assertRaises(ValueError):
                bridge.verify(self.truths, self.signature, mutated)
        with self.assertRaisesRegex(ValueError, "partial transcript"):
            list(bridge.decode(self.raw[:-1]))
        with self.assertRaisesRegex(ValueError, "missing active graph"):
            bridge.verify(self.truths, self.signature, first + b"\n")

    def test_ground_successor_must_equal_bound_object(self):
        graph = {(9, 20, 23)}
        for value, count in ((22, 0), (23, 1), (24, 0)):
            raw = [1, 9, 20, value, 23 if value <= 23 else 0]
            got = bridge.step(("x", 20, "y"), dict(x=9, y=value), graph, ["count", 0], raw)
            self.assertEqual(got, count)


if __name__ == "__main__":
    unittest.main()
