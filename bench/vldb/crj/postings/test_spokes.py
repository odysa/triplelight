"""Soundness at the seed boundary, including cycles, truncation and early pivots."""
import unittest

from ..oracle.graph import Graph, LimitExceeded, offline
from ..prefixes.refine import Budget
from .spoke_checks import bridge, gap
from .spoke_cut import SpokeCut
from .spokes import run


class FrozenWindows(unittest.TestCase):
    def check(self, g, rows, width, plus=True, inverse=False):
        typed = offline(g, rows, plus, inverse)
        counts, truth, paid = run(g, rows, plus, inverse, width)
        self.assertEqual(truth, typed.decisions)
        free = {p for p in rows if g.free(*p, plus) is not None}
        cert = SpokeCut(g, truth, inverse, width, free, paid).solve()
        self.assertTrue(cert["exact"])
        self.assertLessEqual(counts.rounds, cert["lower"])
        self.assertLessEqual(cert["lower"], counts.events)
        self.assertEqual(counts.events, 2*counts.rounds)
        self.assertEqual(counts.relayed, counts.citation_yes)
        return counts

    def test_open_spokes_improve_both_positive_and_negative(self):
        for w in (1, 4):
            for positive in (False, True):
                early = gap(6, positive, w)
                late = gap(6, positive, w, late=True)
                self.assertEqual(early["optimum"], 19 if positive else 37)
                self.assertEqual(late["ordinary"], late["optimum"])
                self.assertEqual(early, gap(6, positive, w, inverse=True))

    def test_bridges_require_both_endpoints(self):
        for w in (1, 4):
            for positive in (False, True):
                graph, rows = bridge(6, positive)
                baseline = gap(6, positive, w)
                for rule in ("axis", "cross"):
                    c, seen, paid = run(graph, rows, True, False, w, rule=rule)
                    cut = SpokeCut(graph, seen, False, w, set(), paid, rule=rule).solve()
                    self.assertEqual(set(seen.values()), {positive})
                    self.assertTrue(cut["exact"])
                    self.assertEqual(c.rect_no+c.rect_yes, 0 if rule == "axis" else 6)
                    self.assertEqual(cut["lower"], baseline["ordinary" if rule == "axis" else "optimum"])

    def test_cycle_and_no_cycle_can_use_the_same_two_windows(self):
        for positive in (True, False):
            g = Graph(range(3), [(0, 1), (2, 0)]+([(1, 2)] if positive else []))
            c = self.check(g, [(1, 2), (0, 0)], 1)
            self.assertEqual((c.rect_yes, c.rect_no), (int(positive), int(not positive)))
            star = self.check(g, [(1, 2), (0, 0)], 1, plus=False)
            self.assertEqual((star.rect_yes, star.rect_no), (0, 0))

    def test_a_negative_diagonal_cannot_overrule_a_meeting(self):
        g = Graph(range(3), [(0, 1), (1, 2)])
        c = self.check(g, [(1, 1), (0, 2)], 1)
        self.assertEqual((c.sealed, c.relayed, c.citation_no), (0, 0, 0))

    def test_online_work_need_not_decrease_with_window_width(self):
        g = Graph(range(7), [(0, 1), (0, 2), (0, 5), (2, 3), (3, 6), (4, 6), (5, 6)])
        rows = [(2, 3), (0, 6), (0, 5), (5, 6)]
        for w, work, optimum in ((1, 8, 7), (4, 10, 6)):
            c, answers, paid = run(g, rows, True, False, w)
            self.assertEqual(c.events, work)
            cut = SpokeCut(g, answers, False, w, set(), paid).solve()
            self.assertEqual((cut["lower"], cut["upper"]), (optimum, optimum))

    def test_unfinished_first_lists_can_only_prove_a_positive(self):
        # The useful neighbor is visible before truncation or list end.
        g = Graph(range(6), [(0, 1), (0, 4), (1, 2), (2, 3), (5, 3)])
        for inverse in (True, False):
            rows = [(2, 1), (3, 0)] if inverse else [(1, 2), (0, 3)]
            c = self.check(g, rows, 1, inverse=inverse)
            self.assertEqual((c.rounds, c.rect_yes), (2, 1))

    def test_a_self_loop_does_not_consume_the_first_spoke(self):
        g = Graph(range(6), [(0, 0), (0, 1)] + [(v, 2) for v in (3, 4, 5)])
        for inverse in (True, False):
            rows = [(2, 1), (2, 0)] if inverse else [(1, 2), (0, 2)]
            c = self.check(g, rows, 1, inverse=inverse)
            self.assertEqual((c.sealed, c.rounds), (1, 4))

    def test_overflow_blocks_a_false_negative_on_the_unretained_neighbor(self):
        for w in (1, 4):
            v, t = 4*w+6, 4*w+7
            edges = [(0, u) for u in range(1, w+1)] + [(0, v), (v, t)]
            edges += [(u, t) for u in range(w+1, v)]
            g = Graph(range(t+1), edges)
            rows = [(u, t) for u in range(1, w+1)] + [(0, t)]
            for inverse in (False, True):
                query = [(b, a) for a, b in rows] if inverse else rows
                c = self.check(g, query, w, inverse=inverse)
                self.assertEqual(c.sealed, 0)
                self.assertEqual(c.citation_no, w)

    def test_a_retained_complete_list_survives_deeper_progress(self):
        g = Graph(range(20), [(0, 1)] + [(1, v) for v in range(2, 8)]
                  + [(v, 8) for v in range(9, 20)])
        # First pair extends beyond the seed EOL and appends the next
        # level. Later the old one-element list suffices for a negative.
        for order in ([(0, 7), (1, 8), (0, 8)], [(1, 8), (0, 7), (0, 8)]):
            c = self.check(g, order, 1)
            self.assertEqual(c.sealed, 1)

    def test_warm_openings_and_free_answers(self):
        for known in (True, False):
            g = Graph(range(3), [(0, 0), (0, 2)] if known else [], known)
            for plus in (False, True):
                for w in (1, 4):
                    rows = [(0, 0), (2, 2), (0, 2), (0, 2), (5, 5), (5, 2)]
                    c = self.check(g, rows, w, plus)
                    if not known:
                        self.assertEqual(c.events, 0)

    def test_budgets_never_report_an_unsolved_optimum(self):
        g = Graph(range(4), [(0, 1), (1, 2), (2, 3)])
        rows = [(0, 3)]
        for width in (0, -1, True):
            with self.assertRaises(ValueError):
                run(g, rows, True, False, width)
        with self.assertRaises(LimitExceeded):
            run(g, rows, True, False, 1, limit=1)
        counts, answers, paid = run(g, rows, True, False, 1)
        receipt = SpokeCut(g, answers, False, 1, set(), paid, Budget(intersections=0)).solve()
        self.assertFalse(receipt["exact"])
        self.assertEqual(receipt["stopped"], "spoke_probes")
        self.assertEqual(receipt["upper"], counts.events)
