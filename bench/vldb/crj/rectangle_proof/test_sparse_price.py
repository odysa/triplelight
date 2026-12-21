"""Independent lower certificate components and eventual cut fallthrough."""
import unittest

from .price_shapes import shape
from .sparse_checks import fixture
from .sparse_price import solve
from .walks import Snapshot


class Pricing(unittest.TestCase):
    def test_distinct_reasons_to_skip_the_cut(self):
        for name, field in [("outlier", "direct"), ("one-cell", "exhaustion"),
                            ("detour", "omissions"), ("blocks", "full_bound"),
                            ("empty", "exhaustion"), ("mixed", "full_bound")]:
            for reverse in (True, False):
                inputs, expected = shape(name, reverse)
                plan, p, fallback = solve(*inputs, inverse=reverse)
                self.assertEqual((p.count, plan.cost, p.exceptions), expected)
                self.assertIsNone(fallback)
                self.assertEqual(p.upper, p.lower)
                self.assertLess(p.marks_matching, p.lower)
                contribution = getattr(p, field)
                if field in ("direct", "exhaustion"):
                    contribution += p.marks_matching
                self.assertEqual(contribution, p.lower)
                if name == "blocks":
                    self.assertGreater(p.full_probes, 0)
                    self.assertLess(p.upper, p.trimmed)

    def test_no_witness_means_keep_the_exact_cut(self):
        plan, p, report = solve(*fixture(2, "detour"))
        self.assertEqual((p.lower, plan.cost, p.upper), (5, 6, 6))
        self.assertEqual(report.optimum, 6)
        self.assertGreater(report.arcs, 0)

    def test_omission_is_orientation_independent_on_the_star_diagonal(self):
        graph = Snapshot(range(4), [(0, 1), (1, 2)])
        a, b = [(0, 5), (3, 7)], [(2, 11), (3, 13)]
        for left, right, inv in ((a, b, False), (b, a, True)):
            plan, p, _ = solve(graph, left, right, plus=False, inverse=inv)
            self.assertEqual(p.count, 146)
            self.assertLessEqual(p.lower, plan.cost)
            self.assertLessEqual(plan.cost, p.upper)

    def test_empty_charges_respect_first_matching(self):
        graph = Snapshot(range(7), [])
        for reverse in (False, True):
            args = ([(s, 1) for s in range(4)], [(t, 1) for t in range(1, 7)])
            plan, p, report = solve(graph, *(args[::-1] if reverse else args),
                                    plus=False, inverse=reverse)
            self.assertEqual((p.count, plan.cost), (3, 4))
            self.assertEqual(p.exhaustion, 0)
            self.assertIsNone(report)

    def test_unknown_predicate_active_identity_only(self):
        graph = Snapshot([0], [], known=False)
        plan, p, report = solve(graph, [(0, 3), (2, 5)], [(0, 7), (2, 11)], plus=False)
        self.assertEqual((p.paired, p.count, plan.cost), (0, 21, 0))
        self.assertIsNone(report)

    def test_checked_weight_before_early_exit(self):
        graph = Snapshot(range(3), [(0, 1), (1, 2)])
        with self.assertRaises(OverflowError):
            solve(graph, [(0, 1 << 63)], [(2, 2)])
