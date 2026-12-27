"""Verify the supplementary populations against the registered primary table."""
import csv
from io import StringIO
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
from sensitivity import sensitivity
from replay import replay


class Sensitivity(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = (ROOT / "sessions.jsonl").read_bytes()
        cls.result = sensitivity(cls.raw)
        cls.rows = list(csv.DictReader(StringIO(cls.result), delimiter="\t"))

    def test_identity(self):
        for payload in (self.raw[:-1], self.raw + b"\n"):
            with self.assertRaisesRegex(ValueError, "measured projection"):
                sensitivity(payload)

    def test_denominators(self):
        groups = {}
        self.assertEqual(len(self.rows), 64)
        for row in self.rows:
            self.assertEqual(sum(int(row[x]) for x in ("wins", "ties", "losses")), 7)
            self.assertEqual(len(row["block_ratios"].split(",")), 7)
            key = row["api"], row["cache"], row["control"]
            group = groups.setdefault(key, {})
            self.assertNotIn(row["subset"], group)
            group[row["subset"]] = row
        self.assertEqual(len(groups), 24)
        for (_, _, ctrl), rows in groups.items():
            if ctrl == "baseline":
                self.assertEqual(set(rows), {"common"})
                continue
            self.assertEqual(set(rows), {"common", "added", "all"})
            for key in ("queries", "control_ns", "meeting_ns"):
                self.assertEqual(int(rows["common"][key]) + int(rows["added"][key]),
                                 int(rows["all"][key]))

    def test_registered(self):
        original = json.loads(replay(self.raw, "72521f062b75dd1d30b5cf855d426483af6c74d584cab86296949abcde5a7418"))
        for row in self.rows:
            ctrl = row["control"]
            if row["subset"] != "common" or ctrl not in ("baseline", "heuristic"):
                continue
            primary = original["strata"][row["api"] + "." + row["cache"]]
            check = primary["paired"]["meeting_vs_" + ctrl]
            self.assertEqual(row["block_ratios"].split(","), [b["speedup"] for b in check["by_block"]])
            stat = check["seven_block_speedups"]
            self.assertEqual(row["speedup"], stat["geometric_mean"])
            omitted = stat["leave_one_block_out_geometric_mean"]
            self.assertEqual((row["min_without_one"], row["max_without_one"]),
                             (omitted["low"], omitted["high"]))

    def test_published_table(self):
        self.assertEqual(self.result.encode(), (ROOT / "sensitivity.tsv").read_bytes())


if __name__ == "__main__":
    unittest.main()
