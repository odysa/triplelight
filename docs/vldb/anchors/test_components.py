"""The arithmetic control is independent of both Rust and the native graph."""

import unittest
from itertools import product

from . import components, trials
from factor_compressed_receipts import read


class Work(unittest.TestCase):
    def test_controls(self):
        plan = components.prediction()
        self.assertEqual(plan, read(trials.SCHEDULE.parent / "work-plan.json"))
        self.assertEqual((plan["controls"], plan["rows"]), (16, 337))
        for row in plan["details"]:
            with self.subTest(row["label"]):
                key = row["count"]
                reply = row["select"]
                self.assertEqual((key["cells"], key["leaf_ids"], key["passes"]), (0, 0, 1))
                if row["rows"] == 0:
                    self.assertEqual(key, reply)
                else:
                    self.assertEqual(key["keys"] * 2, reply["keys"])
                    self.assertEqual(key["witnesses"] * 2, reply["witnesses"])
                    self.assertLessEqual(reply["leaf_ids"], row["rows"] * key["leaves"])
                    self.assertGreaterEqual(reply["counts"], key["counts"])
                    self.assertLessEqual(reply["counts"], key["counts"] * 2)

    def test_stop_only_after_a_zero(self):
        # Each factor owns one mandatory witness and one private leaf
        # of degree 0, 1, 2 or 3. The Cartesian product is explicit.
        for degrees in product(range(4), repeat=3):
            parts = [components.Component(1, 1, d, 1, 1, d) for d in degrees]
            a, b, c = parts
            together = a * b * c
            self.assertEqual(together, a * (b * c))
            count, project = components.ledger(together, 0, 3)
            stop = degrees.index(0) + 1 if 0 in degrees else len(degrees)
            rows = list(product(*(range(d) for d in degrees)))
            self.assertEqual(together.rows, len(rows))
            self.assertEqual(count["counts"], stop)
            self.assertEqual(project["cells"], 6 * len(rows))
            self.assertEqual(project["leaf_ids"], sum(degrees) if rows else 0)
