"""Mutation tests for cross-packet relationships, using only public records."""

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from verify import compare, load


class Relationships(unittest.TestCase):
    def setUp(self):
        self.moment = load("moments/aggregates.json")
        self.gram = load("gram/aggregates.json")
        self.fold = load("fold/moment-only.json")
        self.lineage = load("source/lineage.json")

    def rejects(self, label):
        with self.assertRaisesRegex(ValueError, label):
            compare(self.moment, self.gram, self.fold, self.lineage)

    def test_wrong_run(self):
        self.gram["moments"]["outer_ns"][1] += 1
        self.rejects("earlier run")

    def test_wrong_diagonal(self):
        self.fold["diagonal_sum"] -= 1
        self.rejects("fold disagreement")

    def test_confused_population(self):
        self.moment["screen"]["totals"][1] -= 1
        self.rejects("workload overlap")

    def test_preserved_total_with_wrong_decisions(self):
        panel = self.gram["coverage"]["moments_panel"]
        panel[0] += 1
        panel[1] -= 1
        self.rejects("earlier panel")

    def test_swapped_blocks(self):
        order = self.lineage["schedule"]
        order[1], order[0] = order[0], order[1]
        self.rejects("schedules")

    def test_wrong_space_accounting(self):
        self.gram["trials"][1]["build"]["output"][1] += 1
        self.rejects("retained file")

    def test_reversal_in_one_block(self):
        self.gram["trials"][1]["cold"]["total_ns"] = 1
        self.rejects("paired outcome")


if __name__ == "__main__":
    unittest.main()
