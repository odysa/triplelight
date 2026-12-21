"""Activation work, memory, witness order and typed result checks."""
import copy
import unittest

import contact_activation as trial
import contact_demo as demo
import contact_shapes
from test_contact_demo import closure
from test_contact_pressure import archive, ROOT


class Activation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = archive(ROOT / "activation/ledger.json.gz")

    def row(self, name, arm):
        return copy.deepcopy(next(row for row in self.data["rows"]
                                  if (row["name"], row["arm"]) == (name, arm)))

    def test_deep_and_delayed_answers_by_direct_closure(self):
        for name, (_, n, _) in contact_shapes.DYNAMIC.items():
            if n <= 127:
                with self.subTest(name=name):
                    self.assertEqual(closure(demo.graph(name)), demo.expected(name))

    def test_new_policies_cannot_fall_back_to_another_strategy(self):
        for arm in demo.SUCCESSORS:
            flags = demo.worker_args(None, 0, arm, "control", "column")
            self.assertEqual((flags.crj, flags.factor), ("meeting", arm))

    def test_reject_incomplete_and_wrong_source_even_if_bags_match(self):
        successful = [row for row in self.data["rows"] if row["status"] == "ok"]
        self.assertLess(len(successful), len(self.data["rows"]))
        with self.assertRaisesRegex(ValueError, "attempt set"):
            trial.verify(dict(self.data, rows=successful))
        meta = dict(self.data["meta"], tree="0"*40)
        with self.assertRaisesRegex(ValueError, "wrong build"):
            trial.verify(dict(self.data, meta=meta))

    def test_distinguish_dense_checks_from_sparse_activation(self):
        row = self.row("barrier", "contact-frontier")
        row["dispatch"][0]["contact_local_hops"] += 1
        with self.assertRaisesRegex(ValueError, "barrier"):
            trial.check_successor(row)
        row = self.row("private", "contact-pivot")
        row["dispatch"][0]["contact_promotions"] = 0
        with self.assertRaisesRegex(ValueError, "private witness"):
            trial.check_successor(row)

    def test_index_and_link_growth_are_separately_charged(self):
        row = self.row("barrier", "contact-pivot")
        row["dispatch"][0]["contact_jump_bytes"] = 0
        with self.assertRaisesRegex(ValueError, "arrival index"):
            trial.check_successor(row)
        row = self.row("private", "contact-pivot")
        row["dispatch"][0]["contact_index_bytes"] -= 12
        with self.assertRaisesRegex(ValueError, "roster"):
            trial.check_successor(row)

    def test_the_prior_retirement_worker_reproduces_logical_work(self):
        old = archive(ROOT / "retire/ledger.json.gz")
        prior = {demo.identity(r): r for r in old["rows"] if r["arm"] == "contact-retire"}
        observed = 0
        for current in self.data["rows"]:
            before = prior.get(demo.identity(current))
            if not before or before["status"] != "ok" or current["status"] != "ok":
                continue
            self.assertEqual((before["typed"], before["factors"]), (current["typed"], current["factors"]))
            for key in (*trial.WORK, "demand_sha256", "pairs", "peak_bytes"):
                self.assertEqual(before["dispatch"][0][key], current["dispatch"][0][key])
            observed += 1
        self.assertEqual(observed, 240)
