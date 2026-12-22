"""Coverage and refusal checks for separate subject-ledger validation of derived products."""

from collections import Counter
from pathlib import Path
import unittest

from . import product_reference as ref
from factor_compressed_receipts import read
from factor_scope import digest

ROOT = Path(__file__).resolve().parents[2] / "bench/results"
PLAN = ROOT / "wd-product-reference/registration.json"
PIN = "ab91856bce2a660f92ff28d3203fb94d7b27d60e52eb4b8ddee4270057e67c33"


class Limits(unittest.TestCase):
    def test_result_width_and_row_cut_are_distinct(self):
        for n, label in [
            (None, "unknown"), (0, "zero"), (1, "positive_within_cap"), (100000, "positive_within_cap"),
            (100001, "large_i64"), ((1 << 63) - 1, "large_i64"), (1 << 63, "unsigned_only"),
            ((1 << 64) - 1, "unsigned_only"), (1 << 64, "wide"), ((1 << 128) - 1, "wide"),
            (1 << 128, "overflow")
        ]:
            self.assertEqual(ref.band(n), label)
        for invalid in (-1, 0.0, True):
            with self.assertRaises(ValueError):
                ref.band(invalid)

    def test_threshold_and_lower_bound_do_not_establish_a_count(self):
        q = ref.Claim("one", b"sample", "trial", 100001, False)
        for thresholds, kind in [(set(), "native_only"), ({"one"}, "threshold_only")]:
            entry = ref.panel([q], {}, {}, thresholds)
            self.assertEqual(entry["bands"], {"unknown": 1})
            self.assertEqual(entry["delivery"], {kind: 1})
        self.assertEqual(ref.delivery(None, False, 0), "open")
        with self.assertRaises(ValueError):
            ref.delivery(100000, True, 0)
        with self.assertRaises(ValueError):
            ref.evidence(q, {}, {"one": 100000})

    def test_repeated_or_contradictory_captures_are_not_new_evidence(self):
        q = ref.Claim("one", b"q", "trial", 0, False)
        exact = ref.Claim("two", b"r", "control", 0, True)
        both = {"one": 0}
        self.assertEqual(ref.evidence(q, both, both), ("both", 0))
        self.assertEqual(ref.evidence(q, {}, both), ("subject", 0))
        self.assertEqual(ref.evidence(q, both, {}), ("prior", 0))
        with self.assertRaises(ValueError):
            ref.evidence(q, both, {"one": 1})
        with self.assertRaises(ValueError):
            ref.evidence(exact, {"two": 1}, {})
        with self.assertRaises(ValueError):
            ref.panel([q, q], {}, {}, set())
        reused = ref.Claim("another", b"q", "control", 0, False)
        with self.assertRaises(ValueError):
            ref.panel([q, reused], {}, {}, set())

    def test_width_uses_the_independent_count_even_if_the_floor_vanishes(self):
        q = ref.Claim("one", b"q", "trial", 0, False)
        result = ref.panel([q], {}, {"one": 1 << 74}, set())
        self.assertEqual(result["wide_bits"], [dict(lower=0, exact=75, cases=1)])
        self.assertEqual(result["bounds"], {"strict": 1})


class Scope(unittest.TestCase):
    def test_reference_assignments_are_pinned_before_native_replay(self):
        self.assertEqual(digest(PLAN.read_bytes()), PIN)
        report = read(PLAN)
        self.assertEqual(report["schedules"], ref.SCHEDULES)
        self.assertEqual(report["subject"], ref.subject_union.RECEIPT)
        self.assertEqual(report["assigned"], 333)
        for tag, n in [("terminal", 227), ("guarded", 106)]:
            path = ROOT / f"wd-{tag}-products/schedule.json"
            self.assertEqual(digest(path.read_bytes()), ref.SCHEDULES[tag])
            chart = report["panels"][tag]
            self.assertEqual(chart["overall"]["assigned"], n)
            self.assertEqual(sum(r["assigned"] for r in chart["strata"].values()), n)
            for key in ("origins", "bands", "bounds", "delivery", "transitions"):
                joined = sum((Counter(r[key]) for r in chart["strata"].values()), Counter())
                self.assertEqual(joined, chart["overall"][key])
                self.assertEqual(sum(joined.values()), n)

    def test_distinguish_delivery_screens_from_exact_answer_coverage(self):
        groups = read(PLAN)["panels"].values()
        refusals = sum((Counter(r["strata"]["joint_refusal"]["delivery"]) for r in groups), Counter())
        self.assertEqual(refusals, dict(exact_over=273, threshold_only=2, native_only=1))
        origins = sum((Counter(r["overall"]["origins"]) for r in groups), Counter())
        self.assertEqual(origins, dict(prior=1, subject=305, both=24, neither=3))
        wide = [w["exact"] for r in groups for w in r["overall"]["wide_bits"]]
        self.assertEqual(sorted(wide), [75, 81, 93])
