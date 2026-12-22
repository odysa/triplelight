"""Each direct stage must extend the previous map without editing historical results."""

import unittest

from . import calibrated_union as merge, columns, subject_union
from audit_pack import parse
from prepare import digest

PRIMARY = "9d2890be8ba5dff0368f1e77403cf6f5b408e520ee9e0ba3589950f1246683e6"
EXTENDED = "ec0932700d1a1cbc6d8ce6d5407b5fbc51f165656b3fbd60b256b1c9e6d79862"


class Stages(unittest.TestCase):
    def test_increment_keeps_all_remaining_assignments(self):
        prior = dict(a=0, b=1 << 87)
        self.assertEqual(merge.increment("dcba", prior, dict(prior, d=3)), (["d", "c"], dict(d=3)))
        self.assertEqual(prior, dict(a=0, b=1 << 87))
        for domain, earlier, later in [
            ("aab", prior, prior), ("a", prior, prior), ("ab", prior, dict(b=1 << 87)),
            ("ab", prior, dict(prior, c=3)), ("ab", prior, dict(prior, a=1)),
            ("ab", prior, dict(prior, a=False)), ("ab", prior, dict(prior, b=float(1 << 87))),
            ("abc", prior, dict(prior, c=-1))
        ]:
            with self.assertRaises(ValueError):
                merge.increment(domain, earlier, later)

    def test_frozen_graph_controls_and_denominators(self):
        subjects = subject_union.register()
        primary, later = merge.register()
        order = merge.plan.DIRECT
        left, first = merge.increment(order, subjects, primary)
        rest, last = merge.increment(order, primary, later)
        self.assertEqual((len(left), len(first), len(rest), len(last)), (311, 44, 267, 2))
        self.assertEqual((sum(n == 0 for n in first.values()), sum(n > 100000 for n in first.values())), (1, 37))
        self.assertTrue(all(n > 100000 for n in last.values()))
        previous = merge.SUBJECT
        for name, pin, independent, combined, new, unresolved in [
            ("calibrated", PRIMARY, 1138, 1172, 18, 272), ("extended", EXTENDED, 1139, 1173, 1, 271)
        ]:
            raw = columns.SYNTAX.with_name(name + ".json").read_bytes()
            self.assertEqual(digest(raw), pin)
            summary = parse(raw)
            stage = summary["evidence"][name]
            self.assertEqual((stage["parent"], stage["cross"]["unresolved_above"]), (previous, new))
            self.assertEqual(stage["receipt"]["control"], merge.CONTROL)
            self.assertEqual(stage["receipt"]["diagnostic"], name == "extended")
            self.assertEqual(summary["corpus"]["assigned"], 2658)
            self.assertEqual(summary["corpus"]["independent_excluded"], independent)
            self.assertEqual(summary["corpus"]["combined_excluded"], combined)
            self.assertEqual(summary["delivery"]["all"]["unresolved"], unresolved)
            for label, job in summary["attempts"].items():
                self.assertFalse(job["disputes"])
                self.assertEqual(job["native"].get("mismatch", 0), 0)
                if label.endswith("-meeting"):
                    self.assertEqual(job["statuses"]["memory_limit"],
                                     dict(prior=344, independent_update=211, refusal=34, unresolved=154,
                                          within_rows=8, blank=1))
            previous = pin
