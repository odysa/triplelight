"""Check frozen views against freshly reduced observations."""

import csv
import io
import math
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import replay
from common import ROOT

COUNTS = {
    "A119": dict(
        overview=102,
        pairs=2496,
        tails=148,
        controls=832,
        coverage=202,
        clocks=6516,
        pressure=144,
        processes=74,
        costs=14976,
    ),
    "B126": dict(
        overview=88,
        pairs=550,
        tails=80,
        controls=275,
        coverage=176,
        clocks=4851,
        setup=11,
        physical=33,
        support=110,
    ),
}
PRINTED = {"A119": ("overview", "pressure"), "B126": ("overview", "support")}


class TestViews(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sources = {k: replay.replay(k) for k in COUNTS}

    def test_all_view_denominators(self):
        for key, views in COUNTS.items():
            self.assertEqual(set(views), set(replay.OPTIONS[key]))
            for v, n in views.items():
                rows = list(replay.records(key, *self.sources[key], v))
                self.assertEqual(len(rows), n)

    def test_printed_rows(self):
        for key, views in PRINTED.items():
            for v in views:
                output = io.StringIO()
                replay.render(key, self.sources[key], v, output)
                output.seek(0)
                fresh = csv.DictReader(output, delimiter="\t", strict=True)
                with (ROOT / "tables" / f"{key}-{v}.tsv").open(newline="") as f:
                    archived = csv.DictReader(f, delimiter="\t", strict=True)
                    self.assertEqual(fresh.fieldnames, archived.fieldnames)
                    for r, saved in zip(fresh, archived, strict=True):
                        for k, x in r.items():
                            if k in ("ratio", "leave_min", "leave_max") and x:
                                self.assertTrue(math.isclose(float(x), float(saved[k]), rel_tol=2e-13))
                            else:
                                self.assertEqual(saved[k], x)

    def test_experiment_boundaries(self):
        for key, other in (("A119", "support"), ("B126", "pressure")):
            with self.assertRaisesRegex(ValueError, "view unavailable"):
                list(replay.records(key, *self.sources[key], other))
        b = list(replay.records("B126", *self.sources["B126"], "support"))
        self.assertEqual(sum(r["kernels"] == 0 for r in b), 8)
        self.assertTrue(all("ratio" not in r for r in b if not r["kernels"]))


if __name__ == "__main__":
    unittest.main()
