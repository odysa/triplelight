"""Independent checks of phase boundaries, reversible walks and hard memory limits."""
from itertools import product
from random import Random
import unittest

from ..oracle.cut import Certificate, FREE, PrefixCut
from ..oracle.graph import Cursor, Graph, LimitExceeded, offline
from .frontier import Frontier
from .offline import calendar, dynamic
from .schedule import limits, replay
from .traversal import _Cursor, execute
from .witness import rotating


def dense(clauses):
    """Solve the complete prefix network on the given, unexpanded clauses."""
    left, right = {}, {}
    for (s, i), (t, j) in clauses:
        left.setdefault(s, set()).add(i)
        right.setdefault(t, set()).add(j)
    cut = PrefixCut(left, right)
    for (s, i), (t, j) in clauses:
        cut.imply(cut.forward[s][i], cut.reverse[t][j])
    result = cut.solve()
    return tuple({k: v for k, v in side.items() if v} for side in (result.forward, result.reverse))


class FrontierTests(unittest.TestCase):
    def test_sparse_certificate_for_every_accepted_cut(self):
        rng = Random(485720)
        for _ in range(70):
            frontier = Frontier()
            current = {}, {}
            for _ in range(35):
                s, t = rng.randrange(5), rng.randrange(5)
                next_edge = (s, current[0].get(s, 0) + 1), (t, current[1].get(t, 0) + 1)
                saved = list(frontier._matching.items())
                saved.extend(frontier._forest)
                rank = frontier.rank
                actual = frontier.insert(*next_edge)
                self.assertEqual(actual, dense([*saved, next_edge]))
                self.assertLessEqual(frontier.size, 2 * frontier.rank)
                if rank == frontier.rank:
                    self.assertTrue(all(n <= current[0].get(k, 0) for k, n in actual[0].items()))
                    self.assertTrue(all(n <= actual[1].get(k, 0) for k, n in current[1].items()))
                    self.assertGreater(sum(actual[1].values()), sum(current[1].values()))
                else:
                    self.assertEqual(frontier.rank, rank + 1)
                current = actual

    def test_nearest_counts_reloaded_tokens_instead_of_changed_roots(self):
        rng = Random(8830)
        for _ in range(40):
            frontier = Frontier("near")
            current = {}, {}
            reversed_side = False
            for _ in range(20):
                s, t = rng.randrange(4), rng.randrange(4)
                next_edge = (s, current[0].get(s, 0) + 1), (t, current[1].get(t, 0) + 1)
                edges = [*frontier._matching.items(), *frontier._forest, next_edge]
                left = dense(edges)
                right = dense([(r, l) for l, r in edges])[::-1]
                rank = frontier.rank
                actual = frontier.insert(*next_edge)
                if frontier.rank > rank:
                    def cost(plan):
                        return sum(max(0, n - current[d].get(k, 0))
                                   for d, lengths in enumerate(plan) for k, n in lengths.items())
                    reversed_side = cost(right) < cost(left)
                self.assertEqual(actual, right if reversed_side else left)
                current = actual

    def test_pruning_makes_a_different_future_cut_possible(self):
        frontier = Frontier()
        edges = [((s, 1), (t, 1)) for s, t in [(1, 1), (2, 1), (2, 2), (3, 2)]]
        for edge in edges:
            sparse = frontier.insert(*edge)
        self.assertEqual(sparse, ({1: 1}, {2: 1}))
        self.assertEqual(dense(edges), ({}, {1: 1, 2: 1}))

    def test_first_failure_may_move_a_token_between_roles(self):
        graph = Graph([0, 1, 2], [(0, 2)])
        values, stats = execute(graph, [(0, 1)], 1, "hybrid")
        self.assertEqual(values, [False])
        self.assertEqual((stats.peak, stats.events, stats.backtracks), (1, 2, 1))

    def test_reset_inside_an_unfinished_test(self):
        rows = [(0, 0), (1, 1)]
        certs = {rows[0]: Certificate.witnesses(1, 1), rows[1]: Certificate.witnesses(2, 2)}
        run = replay(rows, certs, 4, "flush")
        self.assertEqual((run.served, run.resets, run.events), (2, 1, 8))
        self.assertEqual(calendar(rows, certs, 2), 3)
        self.assertEqual(dynamic(rows, certs, 2), 3)
        self.assertFalse(replay(rows, certs, 2, "cut").refused)
        self.assertTrue(replay(rows, certs, 2, "flush").refused)

    def test_refusal_discards_all_previous_rows(self):
        graph = Graph([0, 1, 2], [(0, 2), (2, 1)])
        values, stats = execute(graph, [(1, 0), (0, 1)], 1, "hybrid")
        self.assertIsNone(values)
        self.assertEqual(stats.served, 1)
        self.assertTrue(stats.refused)
        self.assertEqual(execute(graph, [(0, 1)], 2, "hybrid")[0], [True])

    def test_tight_for_each_policy_even_with_fresh_keys(self):
        unit = Certificate.witnesses(1, 1)
        for policy in ("cut", "hybrid", "alternate", "near", "flush"):
            for cap in range(1 + (policy == "flush"), 6):
                rank, charge = limits(cap, policy)
                for h in range(1, rank + 1):
                    first = list(rotating(cap, h, policy, 2))
                    rows = list(rotating(cap, h, policy, 3))[:len(first) + 1]
                    self.assertEqual(len(rows), len(set(rows)))
                    certs = dict.fromkeys(rows, unit)
                    stats = replay(rows, certs, cap, policy)
                    first_cost = 1 if policy == "cut" or cap == 1 else 2
                    self.assertEqual(stats.events, 2 * charge + first_cost)
                    self.assertEqual(stats.resets, 2)
                    self.assertLessEqual(stats.peak, cap)
                    if rank <= 3:
                        self.assertEqual(dynamic(rows, certs, h), 2 * (rank + 1 - h) + h)


class OracleTests(unittest.TestCase):
    def test_partial_retention_between_thresholds(self):
        rows = [(0, 1), (2, 3), (0, 1)]
        certs = {rows[0]: Certificate.witnesses(3, 8), rows[1]: Certificate.witnesses(2, 8)}
        # One of three first-prefix records survives the middle request.
        self.assertEqual(dynamic(rows, certs, 3), 7)
        self.assertEqual(calendar(rows, certs, 3), 7)

    def test_shared_event_counts_and_large_coordinates(self):
        unit = 10 ** 12
        rows = [(0, 1), (0, 2), (3, 2)]
        certs = dict.fromkeys(rows, Certificate.witnesses(unit, unit))
        self.assertEqual(calendar(rows, certs, unit), 2 * unit)
        with self.assertRaises(LimitExceeded):
            dynamic(rows, certs, unit, limit=20)
        with self.assertRaises(LimitExceeded):
            calendar(rows, certs, unit, limit=7)

    def test_exact_on_meetings_and_missing_axes(self):
        rows = [(0, 1), (1, 0), (0, 1)]
        certs = dict.fromkeys(rows, Certificate.witnesses(4, 5, [(1, 2)]))
        for solver in (dynamic, calendar):
            self.assertEqual(solver([], {}, 0), 0)
            self.assertEqual(solver(rows, dict.fromkeys(rows, FREE), 0), 0)
            self.assertIsNone(solver(rows, certs, 2))
            self.assertEqual(solver(rows, certs, 3), 9)
            self.assertEqual(solver(rows, certs, 5), 7)

    def test_three_node_shapes_and_both_closure_rules(self):
        rng = Random(742667)
        rows = [*product(range(3), repeat=2), (1, 1)]
        for _ in range(20):
            graph = Graph(range(3), [p for p in rows if rng.randrange(2)])
            for plus, inverse in product((False, True), repeat=2):
                batch = offline(graph, rows, plus, inverse)
                for flag, certs in enumerate((batch.one_sided, batch.meeting)):
                    opt = dynamic(rows, certs, 3)
                    for policy in ("cut", "hybrid", "alternate", "near", "flush"):
                        cap = 6 if policy == "flush" else 3
                        values, stats = execute(graph, rows, cap, policy, plus=plus,
                                                inverse=inverse, meeting=flag)
                        self.assertEqual(stats, replay(rows, certs, cap, policy))
                        if opt is not None:
                            self.assertEqual(values, [batch.decisions[p] for p in rows])
                            self.assertGreaterEqual(stats.events, opt)
                            self.assertLessEqual(stats.events, opt * limits(cap, policy)[1])
                        elif policy != "flush":
                            self.assertTrue(stats.refused)

    def test_no_edges_or_missing_predicate(self):
        graph = Graph([2], [], predicate_known=False)
        rows = [(2, 2), (9, 9), (9, 2)]
        values, stats = execute(graph, rows, 1, "hybrid", plus=False)
        self.assertEqual(values, [True, False, False])
        self.assertEqual(stats.events, 0)
        with self.assertRaises(ValueError):
            execute(graph, rows, 1, "flush")
        with self.assertRaises(ValueError):
            limits(0, "cut")

    def test_undo_restores_adjacency_position_and_first_arrivals(self):
        graph = Graph(range(4), [(0, 0), (0, 2), (0, 3), (2, 1), (3, 0), (3, 1)])
        cur = _Cursor(0, graph.forward)
        for depth in (7, 2, 10, 8, 1, 9, 0, 3, 4, 5, 6, 10):
            cur.resize(depth)
            ref = Cursor(0, graph.forward)
            for _ in range(depth):
                ref.step()
            self.assertEqual((cur.queue, cur.offset, set(cur.arrived)), (ref.pending, ref.offset, ref.arrived))
