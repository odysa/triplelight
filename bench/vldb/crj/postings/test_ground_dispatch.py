"""Validate aggregate search metadata and reject forged frontier or bound moves."""
from copy import deepcopy
import unittest

from .ground_checks import solve
from .ground_dispatch import report, verify
from .report import RESULTS, lines
from .sink_checks import wheel


class PublicOrders(unittest.TestCase):
    def test_pooled_optima_and_input_identity(self):
        rows = lines(RESULTS / "sink" / "ground.jsonl")
        checked = report(rows)
        for w, optimum in (("w1", 346080), ("w4", 331394)):
            self.assertEqual(sum(r["lower"] for r in checked[w]), optimum)
            self.assertTrue(all(r["upper"] == r["lower"] for r in checked[w]))
        with self.assertRaises(ValueError):
            report(rows[::-1])
        for key in ("cost", "extra_events", "branch", "probes"):
            changed = deepcopy(rows)
            changed[-1]["predictions"]["w4"]["history"][-1][key] += 1
            with self.assertRaises(ValueError):
                report(changed)

    def test_branched_ledger(self):
        graph, rows = wheel(3, 5, 1)
        result = solve(graph, rows, True, False, 1)
        self.assertEqual(verify(result, result["work"], len(rows)), (7, 7))
        conflict = next(x for x in result["history"] if x["conflict"])
        conflict["conflict"] = 0
        with self.assertRaises(ValueError):
            verify(result, result["work"], len(rows))
