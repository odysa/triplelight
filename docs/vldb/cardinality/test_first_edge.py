"""The control reordering phase must retain its two independently failed control gates."""
import unittest

from . import checked, first_edge, followup, java
from audit_pack import parse
from prepare import digest


class OrderControls(unittest.TestCase):
    def test_separate_gates(self):
        where = java.EVIDENCE
        summary, _, _ = checked.reconcile(where)
        self.assertEqual(summary, parse((where / "checked.json").read_bytes()))
        self.assertTrue(summary["original_strict_failure"])
        self.assertTrue(checked.blocked(summary))
        self.assertEqual(followup.read(where, where)[followup.CONTROL]["status"], "timeout")
        with self.assertRaisesRegex(ValueError, "unresolved"):
            checked.counts(where)
        self.assertEqual(len(checked.subject_counts(where)), 1148)

    def test_driver_only(self):
        settings = first_edge.settings(java.EVIDENCE)
        self.assertEqual(settings["order"], {"class_link": 2, "leaf_link": 5})
        copies = first_edge.transformed()
        self.assertEqual(digest(copies["BindingCount.java"]),
                         "22b081594148e00b20edda2f506bac94b8e07b008753448ce7e8b15bc361191a")
        self.assertEqual(digest(copies["HdtSizes.java"]),
                         "6f105f2bb683fe5fc6ffb499a828441cf987fd1c765042ed0df1e92fa7e09c0a")

    def test_exact_numeric_controls(self):
        first = b"J 0 count 0 180000000 1350000000 0 0 0\n"
        second = b"J 1 timeout - 500 450 100 100 1\n"
        end = b"E 2\n"
        controls = first_edge.validate(first + second + end)
        self.assertEqual(controls["class_link"]["rows"], 0)
        self.assertIsNone(controls["leaf_link"]["rows"])
        for bad in (b"J 0 count 0 180000001 1 0 0 0\n", b"J 0 count 1 1 1350000001 0 0 0\n",
                    b"J 0 timeout 0 1 1 0 0 0\n", b"J 0 leaf_join - 0 0 0 0 0\n"):
            with self.assertRaises(ValueError):
                first_edge.validate(bad + second + end)
