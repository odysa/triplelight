"""Negative controls for the offline reader and independent arithmetic checks."""
from copy import deepcopy
from fractions import Fraction
from math import prod
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import report
import verify


class Packet(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = verify.parse((ROOT / "aggregates.json").read_bytes())

    def invalid(self, *changes):
        data = deepcopy(self.data)
        for path, value in changes:
            cursor = data
            for key in path[:-1]:
                cursor = cursor[key]
            cursor[path[-1]] = value
        with self.assertRaises(ValueError):
            verify.validate(data)

    def test_private_fields_and_bad_json(self):
        with self.assertRaises(ValueError):
            verify.parse(b'{"x":1,"x":2}')
        for bad in [True, "identifier", 1.0, -1, None, 1 << 63]:
            with self.subTest(bad=bad):
                self.invalid((["format"], bad))
        self.invalid((["trials", 0, "build", "extra"], 12))

    def test_trials_and_matching(self):
        self.invalid((["trials"], self.data["trials"][:-1]))
        self.invalid((["trials", 0, "cutoff"], 16))
        self.invalid((["schedule", 1], self.data["schedule"][2]))
        self.invalid((["coverage", "gram_batches"], 35))

    def test_bad_observation(self):
        for field, value in [(["stages_ns", 2], 1), (["pages", 0], 1), (["events", 3], 1),
                             (["peaks", 1], verify.MEMORY), (["sample", 2], 1),
                             (["group_us"], 0), (["output", 1], 1), (["outer_ns"], 42)]:
            with self.subTest(field=field):
                self.invalid((["trials", 0, "build", *field], value))
        self.invalid((["trials", 7, "reopen", "pages", 1], 0))
        self.invalid((["trials", 4, "reopen", "peaks", 0], 100000))
        self.invalid((["trials", 12, "reopen", "blocks", 0], 1))

    def test_counts_and_accounting(self):
        for field in ["matrix_bytes", "tiles", "posting_bytes", "matched_rows", "file_bytes",
                      "strict_bytes", "explicit_pairs", "core_bytes"]:
            with self.subTest(field=field):
                self.invalid((["arms", 1, field], [0]*5 if field == "tiles" else 0))
        self.invalid((["arms", 0, "strict_mass"], 10**12))
        self.invalid((["arms", 0, "decoded_postings"], 1))
        self.invalid((["geometry", "cross_mass"], 0))
        self.invalid((["coverage", "moments_whole", 1], 11))
        self.invalid((["coverage", "over"], 0))
        self.invalid((["moments", "matrix_bytes"], 1))

    def test_extreme_width_bounds(self):
        from itertools import product
        for n in range(1, 5):
            groups = {}
            for widths in product(range(2, 7), repeat=n):
                groups.setdefault(sum(widths), set()).add(sum(k*(k-1)//2 for k in widths))
            for mass, counts in groups.items():
                for k in counts:
                    verify.check_band(n, mass, k, 2, 6)
                for k in (min(counts)-1, max(counts)+1):
                    with self.assertRaises(ValueError):
                        verify.check_band(n, mass, k, 2, 6)

    def test_geometric_means_and_paired_directions(self):
        triples = list(zip(*(self.data["trials"][i::3] for i in range(3)), strict=True))
        for phase in ("build", "cold", "reopen"):
            for j in (1, 2):
                pairs = [(block[j][phase]["total_ns"], block[0][phase]["total_ns"])
                         for block in triples]
                self.assertTrue(all(a < b if phase == "build" else a > b for a, b in pairs))
                observed, mean = report.ratios(*zip(*pairs, strict=True))
                expected = [Fraction(a, b) for a, b in pairs]
                self.assertEqual(observed, list(map(float, expected)))
                self.assertAlmostEqual(mean**6 / float(prod(expected)), 1, places=12)

    def test_reuse_convention(self):
        def cost(row, n):
            return sum(row[k]["total_ns"] for k in ("build", "cold")) + n*row["reopen"]["total_ns"]

        for i in range(0, 18, 3):
            e, h, t = self.data["trials"][i:i+3]
            for a in (h, t):
                k = report.horizon(a, e)
                self.assertLessEqual(cost(a, k), cost(e, k))
                self.assertGreater(cost(a, k+1), cost(e, k+1))

    def test_release(self):
        verify.verify_manifest()
        verify.validate(self.data)
        self.assertEqual(report.render(self.data).encode(), (ROOT / "RESULTS.md").read_bytes())


if __name__ == "__main__":
    unittest.main()
