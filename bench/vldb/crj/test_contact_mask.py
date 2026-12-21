"""Small-graph closure, failure retention and memory accounting for suppression."""
import copy
import unittest

import contact_demo as demo
import contact_mask as trial
from contact_mask_shapes import EXTRA
from test_contact_demo import closure
from test_contact_pressure import archive, ROOT


class Masks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = archive(ROOT / "mask/ledger.json.gz")

    def row(self, name, arm):
        return copy.deepcopy(next(row for row in self.data["rows"]
                                  if (row["name"], row["arm"], row["sweep"], row["status"])
                                  == (name, "contact-"+arm, "row", "ok")))

    def test_controlled_products_match_direct_bag_closure(self):
        for name, (_, n, _) in EXTRA.items():
            if n <= 128:
                with self.subTest(name=name):
                    self.assertEqual(closure(demo.graph(name)), n*n)

    def test_every_arm_and_attempt_is_required(self):
        for arm in trial.ARMS:
            flags = demo.worker_args(None, 0, arm, "control", "row")
            self.assertEqual((flags.crj, flags.factor), ("meeting", arm))
        with self.assertRaisesRegex(ValueError, "attempt set"):
            trial.verify(dict(self.data, rows=self.data["rows"][1:]))
        with self.assertRaisesRegex(ValueError, "wrong build"):
            trial.verify(dict(self.data, meta=dict(self.data["meta"], source="a"*40)))

    def test_dyadic_membership_requires_more_than_branching(self):
        branch, fold = (self.row("dyadic", plan)["dispatch"][0] for plan in ("branch", "fold"))
        self.assertEqual(branch["pairs"], fold["pairs"])
        self.assertEqual(branch["events"], fold["events"])
        self.assertGreater(branch["mask_nodes"], 2*fold["mask_nodes"])

    def test_ordinal_and_local_work_are_distinct(self):
        bits, fold, switch = (self.row("alternation", k)["dispatch"][0] for k in ("bits","fold","switch"))
        self.assertEqual(bits["contact_ordinal_checks"], 8383)
        self.assertEqual(fold["contact_ordinal_checks"], 382)
        self.assertEqual((fold["mask_queries"], fold["mask_nodes"]), (507,5174))
        self.assertEqual((fold["mask_bits"], fold["mask_cleared"]), (120,114))
        self.assertEqual(switch["rank_alternations"], 1)
        self.assertLess(switch["mask_nodes"], fold["mask_nodes"])

    def test_reject_counter_and_reservation_mutations(self):
        for key, value, error in [("mask_bytes", 0, "incorrect memo charge"),
                                  ("mask_limited", True, "unfunded memo"),
                                  ("mask_cleared", 999999, "lost suppression bits"),
                                  ("mask_probes", 0, "unclassified leaf"),
                                  ("contact_index_bytes", 0, "rank index"),
                                  ("contact_jump_bytes", 4, "duplicate local")]:
            with self.subTest(key=key):
                row = self.row("alternation","fold")
                row["dispatch"][0][key] = value
                with self.assertRaisesRegex(ValueError,error):
                    trial.check_index(row)

    def test_prior_packed_rank_control_buys_identical_events(self):
        old = archive(ROOT / "rank/ledger.json.gz")
        prior = {demo.identity(r): r for r in old["rows"] if r["arm"]=="contact-bits"}
        count = 0
        for row in self.data["rows"]:
            before = prior.get(demo.identity(row))
            if before is None or row["status"] != "ok" or before["status"] != "ok":
                continue
            self.assertEqual((before["typed"],before["factors"]), (row["typed"],row["factors"]))
            for key in (*trial.WORK, "contact_paid", "pairs", "contact_ordinal_checks",
                        "rank_alternations", "demand_sha256", "peak_bytes"):
                self.assertEqual(before["dispatch"][0][key],row["dispatch"][0][key])
            count += 1
        self.assertEqual(count,72)

    def test_budget_limits_preserve_partial_admissions_and_refusals(self):
        import contact_mask_units as units

        receipts = archive(ROOT / "mask/units.json.gz")
        self.assertEqual(units.verify(receipts),
                         dict(correct=76, refused=8, partial=12, released=4, declined=7))
        for flag, key, error in [("mask_limited", "mask_fills", "partial admission"),
                                 ("rank_released", "rank_released_after", "release boundary"),
                                 ("fallback", "fallback", "missing refusal")]:
            changed = copy.deepcopy(receipts)
            row = next(r for r in changed["rows"] if r["dispatch"].get(flag))
            row["dispatch"][key] = 0
            with self.assertRaisesRegex(ValueError, error):
                units.verify(changed)
        with self.assertRaisesRegex(ValueError, "pressure attempts"):
            units.verify(dict(receipts, rows=receipts["rows"][1:]))
