"""Check blind charging, deterministic pivots, cancellation and role sharing."""
import unittest

from ..oracle.graph import Graph, LimitExceeded
from .sink import _explore, run
from .sink_checks import check, hidden, wheel


class SinkCases(unittest.TestCase):
    def test_tarjan_first_pop_and_early_verdict(self):
        arcs = {0: [1, 5], 1: [2], 2: [1, 3], 3: [4], 4: [3], 5: []}
        visits = []

        def inspect(i, depth):
            visits.append((i, depth))
            return None, arcs[i]

        self.assertEqual(_explore(0, inspect), (None, [4, 3]))
        self.assertEqual(visits, list(zip(range(5), range(1, 6))))
        self.assertEqual(_explore(0, lambda i, _: (False if i == 2 else None, arcs[i])), ((2, False), ()))

    def test_repeated_shared_role_and_step_order(self):
        graph, rows = wheel(3, 3, 1)
        ledger = []
        counts, optimum, _ = check(graph, rows, True, False, 1)
        self.assertEqual((counts.events, counts.rounds, optimum), (14, 5, 5))
        run(graph, rows, True, False, 1, charge=lambda c, t: ledger.append((c, t)))
        a, b, c = [s for s, _ in rows]
        t = rows[0][1]
        self.assertEqual(ledger[3], ((2, 1, 0), (("f", c, 2), ("r", t, 4), ("f", b, 2), ("f", a, 2))))
        for w in (1, 4):
            x, result = run(graph, rows + rows, True, False, w)
            self.assertEqual((x.cycle_rounds, list(result.values())), (2, [True]*3))
            reverse, _, _ = check(graph, [(t, s) for s, t in rows], True, True, w)
            self.assertEqual((reverse.max_scc, reverse.max_roots), (3, 4))
            self.assertEqual(hidden(4, 16, w)["events"], 83)

    def test_zero_edges_missing_predicate_and_empty_batch(self):
        for known in (True, False):
            g = Graph([0, 1], [], known)
            for rows in ([], [(0, 0)], [(1, 0), (0, 0), (1, 1), (2, 2)]):
                for plus in (True, False):
                    c, best, _ = check(g, rows, plus, False, 1)
                    if not known or not rows:
                        self.assertEqual((c.events, best), (0, 0))

    def test_two_unresolved_rectangles_form_a_cycle(self):
        graph = Graph(range(4), [(0, 1), (1, 0), (2, 3), (3, 2)])
        for width in (1, 4):
            c, optimum, _ = check(graph, [(0, 2), (1, 3)], True, False, width)
            self.assertEqual((c.rounds, c.events, c.edges, optimum), (5, 16, 8, 8))
            self.assertEqual((c.cycle_rounds, c.max_scc, c.max_roots), (3, 2, 4))
            self.assertEqual((c.citation_miss, c.live), (21, 7))

    def test_returns_and_unadvanced_opposite_frontier(self):
        g = Graph(range(7), [(0, 0), (0, 1), (1, 2), (2, 1), (3, 0), (4, 0), (5, 6)])
        rows = [(3, 6), (0, 6), (1, 6), (0, 0), (1, 1), (3, 6)]
        for plus in (True, False):
            for w in (1, 4):
                check(g, rows, plus, False, w)

    def test_a_later_positive_is_finalized_before_its_requester(self):
        g = Graph(range(6), [(0, 1), (0, 4), (1, 2), (2, 3), (5, 3)])
        rows = [(0, 3), (1, 2)]
        c, result = run(g, rows, True, False, 1)
        self.assertEqual(list(result), rows[::-1])
        self.assertEqual((c.rect_yes, c.rounds, c.max_roots), (1, 2, 2))

    def test_solo_can_save_or_add_a_round(self):
        worse = Graph(range(5), [(0, 4), (1, 1), (1, 2), (2, 1), (2, 4)])
        better = Graph(range(6), [(0, 5), (2, 1), (2, 5), (1, 3), (1, 4)])
        for graph, rows, first, second, best in (
            (worse, [(2, 4), (1, 3), (1, 4)], 6, 8, 5),
            (better, [(2, 5), (1, 4), (1, 5)], 12, 10, 6),
        ):
            for width in (1, 4):
                a, _ = run(graph, rows, True, False, width)
                b, optimum, _ = check(graph, rows, True, False, width, solo=True)
                self.assertEqual((a.events, b.events, optimum), (first, second, best))
                self.assertLess(b.visits, a.visits)
                self.assertEqual(b.probes > a.probes, first < second)

    def test_visit_and_delivery_limits_never_return_partial_answers(self):
        g, rows = wheel(3, 5, 2)
        for kw in (dict(limit=0), dict(limit=7), dict(visits=1)):
            with self.assertRaises(LimitExceeded):
                run(g, rows, True, False, 1, **kw)
        with self.assertRaises(ValueError):
            run(g, rows, True, False, 0)
