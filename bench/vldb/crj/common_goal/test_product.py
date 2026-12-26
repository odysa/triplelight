import unittest

from . import evaluate
from .exhaustive import within_factor
from .oracle import analyze, prepare
from .reference import product_counts


SCC = ((1, 1), (1, 2), (1, 60), (2, 1), (60, 100)) + tuple((x, 100) for x in range(10, 20))


class ProductTests(unittest.TestCase):
    def test_streaming_excludes_a_later_root_already_reached_by_r(self):
        rows = [(1, 100), (2, 100), (10, 100)]
        self.assertIsNone(evaluate(SCC, rows).streaming_product)
        for reverse in (False, True):
            pairs = [(y, x) for x, y in rows] if reverse else rows
            batch = prepare(SCC, pairs, reverse=reverse, inverse=reverse)
            tape, shadow = [], []
            result = analyze(batch, True, streaming_trace=tape)
            w = result.streaming_product
            self.assertEqual(result.accepted, (True, True, True))
            self.assertEqual((len(batch.roots), w.paid_roots), (3, 2))
            self.assertEqual((result.capped_product.opposite, w.opposite), (10, 9))
            self.assertEqual(product_counts(batch, True, capped=True, streaming=True, trace=shadow),
                             (14, 7, 9))
            self.assertEqual(tape, shadow)
            self.assertEqual(tape[0][4], ((100, 10), (1, 1)) if reverse else ((1, 1), (100, 10)))
            self.assertEqual(tape[7][1], 2)  # Count the new root on its first paid step.
            self.assertEqual(tape[7][4], (None, (2, 1)) if reverse else ((2, 1), None))
            self.assertTrue(within_factor(w.events, result.prices.fixed.events, 2))
            self.assertTrue(within_factor(w.distinct, result.prices.distinct.events, 2))

    def test_streaming_excludes_initial_and_fully_skipped_roots(self):
        edges = [(1, 2), (3, 9), (4, 9), (5, 9)]
        rows = [(9, 9), (1, 9), (2, 9), (3, 9), (2, 9)]
        result = evaluate(edges, rows, plus=False, meeting=True)
        self.assertEqual(result.accepted, (True, False, False, True, False))
        w = result.streaming_product
        self.assertEqual((w.paid_roots, w.skips, w.selected, w.opposite), (1, 1, 3, 3))
        zero = evaluate([], [(1, 1)], plus=False, meeting=True).streaming_product
        self.assertEqual((zero.paid_roots, zero.events), (0, 0))

    def test_direct_only_can_overshoot_the_exact_charged_factor(self):
        # R reaches the first root just after both roles have touched 60.
        # Without meetings the next root can repeat all seven cells.
        edges = [(1, 1), (1, 2), (1, 60), (2, 1), (60, 70), (70, 100), (10, 100)]
        rows = [(1, 100), (2, 100)]
        direct = evaluate(edges, rows)
        counts = direct.capped_product
        self.assertEqual((counts.selected, counts.unique_selected, counts.opposite), (15, 8, 10))
        self.assertEqual(product_counts(prepare(edges, rows), False, capped=True), (15, 8, 10))
        self.assertEqual(direct.prices.fixed.events, 10)
        self.assertFalse(within_factor(counts.events, 10, 2))
        meet = evaluate(edges, rows, meeting=True)
        self.assertTrue(within_factor(meet.capped_product.events, meet.prices.fixed.events, 2))

    def test_reused_strong_component_requires_the_cap(self):
        # Both roots deliver the same seven cells in different orders.
        # The opposite sees ten decoys before it can reach vertex 60.
        for meeting in (False, True):
            for plus in (False, True):
                rows = [(1, 100), (2, 100), (1, 100)]
                if not plus:
                    # A free active-domain identity must not increase m.
                    rows.insert(0, (100, 100))
                batch = prepare(SCC, rows, plus=plus)
                self.assertEqual(batch.roots, (1, 2))
                result = evaluate(SCC, rows, plus=plus, meeting=meeting)
                self.assertTrue(all(result.accepted))
                self.assertEqual(result.prices.distinct.events, 7)
                self.assertEqual(result.prices.fixed.events, 14)
                for cap, w in ((False, result.product), (True, result.capped_product)):
                    counters = w.selected, w.unique_selected, w.opposite
                    self.assertEqual(counters, (14, 7, 9 if cap else 10))
                    self.assertEqual(counters, product_counts(batch, meeting, capped=cap))
                    self.assertEqual(within_factor(w.distinct, 7, 2), cap)
                    self.assertTrue(within_factor(w.events, 14, 2))

    def test_a_target_jump_cannot_fund_a_burst(self):
        # Eight identical successful suffixes, then one private winning edge.
        edges = [(x, 331) for x in range(300)]
        edges += [(300, y) for y in range(301, 332)]
        edges += [(x, 300) for x in range(332, 340)] + [(340, 331)]
        rows = [(x, 331) for x in range(332, 341)]
        result = evaluate(edges, rows, meeting=True)
        before = evaluate(edges, rows[:-1], meeting=True)
        self.assertEqual(product_counts(prepare(edges, rows), True, capped=True), (265, 48, 112))
        for name in ("product", "capped_product"):
            a, b = getattr(before, name), getattr(result, name)
            self.assertEqual((a.selected, a.unique_selected, a.opposite), (264, 47, 111))
            self.assertEqual((b.selected, b.unique_selected, b.opposite), (265, 48, 112))
            self.assertLess(112 * 113, 265 * 48)  # Target 113, one delivery available.

    def test_integer_bound_and_empty_batch_after_free_decisions(self):
        n = 1 << 60
        self.assertTrue(within_factor(3 * n, n, 4))
        self.assertFalse(within_factor(3 * n + 1, n, 4))
        self.assertFalse(within_factor(1, 0, 0))
        result = evaluate([], [(1, 1), (2, 1)], plus=False, predicate_known=False, domain=[1])
        self.assertEqual(result.accepted, (True, False))
        self.assertTrue(within_factor(result.capped_product.events, 0, 0))
        self.assertTrue(within_factor(result.capped_product.distinct, 0, 0))
