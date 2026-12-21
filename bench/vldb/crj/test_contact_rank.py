"""Stress replay for several first-hit witnesses and their reservations."""
import copy
import json
import unittest

import contact_demo as demo
import contact_rank as trial
from contact_rank_shapes import PROFILE
from test_contact_demo import closure
from test_contact_pressure import archive, ROOT


class Rank(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = archive(ROOT / "rank/ledger.json.gz")

    def row(self, name, arm, sweep="row"):
        return copy.deepcopy(next(row for row in self.data["rows"] if row["status"] == "ok"
                                  and (row["name"], row["arm"], row["sweep"]) == (name, arm, sweep)))

    def test_small_products_match_independent_reachability(self):
        for name, (_, n, _, _) in PROFILE.items():
            if n == 127:
                with self.subTest(name=name):
                    self.assertEqual(closure(demo.graph(name)), n*n)

    def test_all_controls_are_explicit_and_no_timeout_can_disappear(self):
        for arm in trial.ARMS:
            flags = demo.worker_args(None, 0, arm, "control", "row")
            self.assertEqual((flags.crj, flags.factor), ("meeting", arm))
        successes = [r for r in self.data["rows"] if r["status"] == "ok"]
        self.assertLess(len(successes), len(self.data["rows"]))
        with self.assertRaisesRegex(ValueError, "attempt set"):
            trial.verify(dict(self.data, rows=successes))
        bad_meta = dict(self.data["meta"], source="0"*40)
        with self.assertRaisesRegex(ValueError, "wrong build"):
            trial.verify(dict(self.data, meta=bad_meta))

    def test_explicit_decisions_and_roster_checks_are_separate(self):
        rows = [self.row("alternating4", "contact-" + k)["dispatch"][0]
                for k in ("dense", "runs", "bits")]
        dense, runs, bits = rows
        self.assertGreater(dense["pairs"], runs["pairs"])
        self.assertEqual(bits["pairs"], runs["pairs"])
        self.assertGreater(runs["contact_ordinal_checks"], 8*bits["contact_ordinal_checks"])
        self.assertEqual(bits["contact_index_bytes"], dense["contact_index_bytes"])
        self.assertLess(bits["contact_index_bytes"], runs["contact_index_bytes"])

    def test_false_activation_and_counter_mutations_are_rejected(self):
        for key, replacement, error in [
                ("contact_policy", "dense", "wrong rank control"),
                ("contact_index_bytes", 1, "static index charge"),
                ("rank_limited", True, "rank table denied"),
                ("rank_layers", 0, "directory growth"),
                ("rank_bytes", 0, "directory growth"),
                ("contact_paid", 0, "unclassified explicit"),
                ("contact_ordinal_checks", 0, "wrong roster")]:
            with self.subTest(key=key):
                row = self.row("dilute7", "contact-bits", "column")
                row["dispatch"][0][key] = replacement
                with self.assertRaisesRegex(ValueError, error):
                    trial.check_index(row)

    def test_one_byte_denial_is_preserved_before_and_after_the_guard(self):
        folder = ROOT / "rank"
        p = json.loads((folder / "preflight.json").read_text())
        self.assertEqual(p["final_tree"], trial.TREE)
        self.assertEqual(p["patch_sha256"], demo.checksum((folder / "preflight.diff.gz").read_bytes()))
        self.assertIsNone(p["observed"])
        self.assertEqual(p["expected"], 6 * p["n"] * (p["n"] - 1))
        self.assertEqual(p["unbounded"]["peak_bytes"], p["cap"] + 1)
        refused = p["refused"]
        self.assertEqual((refused["reason"], refused["events"], refused["pairs"]), ("capacity", 131, 0))
        self.assertTrue(refused["fallback"])
        self.assertEqual(len(p["guarded"]), 6)
        for full, limited in zip(p["guarded"][::2], p["guarded"][1::2]):
            self.assertFalse(full["rank_released"] or limited["fallback"])
            self.assertTrue(limited["rank_released"] and limited["rank_limited"])
            self.assertLess(limited["peak_bytes"], full["peak_bytes"])
            self.assertEqual((limited["events"], limited["contact_paid"], limited["rank_full"]),
                             (132, 1, 63))

    def test_the_old_pivot_worker_reproduces_the_split_control(self):
        previous = archive(ROOT / "activation/ledger.json.gz")
        controls = {demo.identity(r): r for r in previous["rows"] if r["arm"] == "contact-pivot"}
        matched = 0
        for row in self.data["rows"]:
            old = controls.get(demo.identity(row))
            if old is None or old["status"] != "ok" or row["status"] != "ok":
                continue
            self.assertEqual((old["typed"], old["factors"]), (row["typed"], row["factors"]))
            for key in (*trial.WORK, "pairs", "demand_sha256", "contact_paid",
                        "contact_ordinal_checks", "contact_index_bytes", "peak_bytes"):
                self.assertEqual(old["dispatch"][0][key], row["dispatch"][0][key])
            matched += 1
        self.assertEqual(matched, 16)
