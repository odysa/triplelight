"""Negative controls for role retirement, prior records and query answers."""
import copy
import unittest

import contact_demo as demo
import contact_retire as retire
import contact_shapes
from test_contact_demo import closure
from test_contact_pressure import archive, ROOT


class Retirement(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = archive(ROOT / "retire/ledger.json.gz")

    def test_meeting_is_required_by_both_arms(self):
        for arm in retire.ARMS:
            flags = demo.worker_args(None, 0, arm, "control", "row")
            self.assertEqual((flags.factor, flags.crj), (arm, "meeting"))
        with self.assertRaisesRegex(ValueError, "unknown contact"):
            demo.worker_args(None, 0, "typo", "control", "row")

    def test_wrong_mode_panel_is_preserved_and_rejected(self):
        path = ROOT / "retire/wrong-mode.json.gz"
        self.assertEqual(demo.checksum(path.read_bytes()),
                         "4c5d332b36248fa00ad64349a8aebc70e6e08f87a1885addf4b3296b1254ced2")
        wrong = archive(path)
        with self.assertRaisesRegex(ValueError, "incomplete receipt"):
            retire.verify(wrong)
        self.assertEqual(wrong["meta"], self.data["meta"])
        result = retire.verify(wrong, paired_control=True)
        self.assertIsNone(result["matched"])
        self.assertEqual(result["statuses"]["contact-retire"], {"ok": 128, "memory_limit": 136})

    def test_nonempty_paths_and_overlapping_groups(self):
        for name, (_, n, _) in contact_shapes.EXTRA.items():
            if n <= 127:
                with self.subTest(name=name):
                    self.assertEqual(closure(demo.graph(name)), demo.expected(name))

    def test_forest_limit_is_enforced_even_with_a_correct_scalar(self):
        row = next(r for r in self.data["rows"] if r["name"] == "forest" and r["arm"] == "contact-retire")
        changed = copy.deepcopy(row)
        changed["dispatch"][0].update(contact_negative_pairs=254, pairs=254)
        with self.assertRaisesRegex(ValueError, "forest bound"):
            retire.check_retirement(changed)

    def test_a_prepaid_row_may_only_be_replaced_once(self):
        row = next(r for r in self.data["rows"] if r["name"] == "blocks" and r["arm"] == "contact-retire")
        changed = copy.deepcopy(row)
        changed["dispatch"][0]["contact_replaced_pairs"] += 1
        with self.assertRaisesRegex(ValueError, "row payments"):
            retire.check_retirement(changed)

    def test_missing_attempt_and_wrong_build_are_detected(self):
        with self.assertRaisesRegex(ValueError, "attempt set"):
            retire.verify(dict(self.data, rows=self.data["rows"][:-1]))
        changed = dict(self.data, meta=dict(self.data["meta"], source="0" * 40))
        with self.assertRaisesRegex(ValueError, "build"):
            retire.verify(changed)

    def test_full_budget_control_logical_work_repeats_exactly(self):
        old = archive(ROOT / "pressure/ledger.json.gz")
        by_id = {demo.identity(r): r for r in old["rows"]
                 if r["memory_mb"] == 128 and r["version"] == "ranges"}
        count = 0
        for row in self.data["rows"]:
            if (prior := by_id.get(demo.identity(row))) is None:
                continue
            self.assertEqual((row["typed"], row["factors"]), (prior["typed"], prior["factors"]))
            for key in ("events", "edges", "pairs", "rounds", "seeks", "peak_bytes", "demand_sha256"):
                self.assertEqual(prior["dispatch"][0][key], row["dispatch"][0][key])
            count += 1
        self.assertEqual(count, 160)
