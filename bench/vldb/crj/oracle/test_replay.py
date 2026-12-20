"""Direct semantic and trajectory checks, independent of path execution."""
import copy
from itertools import product
import unittest

from .cut import minimum
from .graph import Graph, LimitExceeded, offline
from .replay import STRATEGIES, assess, simulate


def transitive(nodes, arcs):
    reachable = set(arcs)
    for k in nodes:
        reachable.update((a, b) for a in nodes for b in nodes
                         if (a, k) in reachable and (k, b) in reachable)
    return reachable


class ReplayTests(unittest.TestCase):
    def test_all_three_node_digraphs(self):
        vertices = range(3)
        possible = list(product(vertices, repeat=2))
        # Also include one active node under a different predicate and one off graph.
        rows = list(product(range(5), repeat=2)) + [(1, 2), (2, 2)]
        for mask in range(1 << len(possible)):
            edges = [e for bit, e in enumerate(possible) if mask >> bit & 1]
            graph = Graph(range(4), edges)
            closure = transitive(vertices, edges)
            for plus, inverse in product((False, True), repeat=2):
                expected = {(s, t): ((t, s) if inverse else (s, t)) in closure
                            or (not plus and s == t and s in graph.nodes) for s, t in rows}
                batch = offline(graph, rows, plus, inverse)
                self.assertEqual(batch.decisions, expected)
                for mode in STRATEGIES:
                    trace = simulate(graph, rows, plus, inverse, mode)
                    self.assertEqual({(s, t): answer for _, s, t, _, answer in trace["decisions"]}, expected)
                    if mode in ("paired", "meeting"):
                        opt = minimum(batch.meeting if mode == "meeting" else batch.one_sided).cost
                        self.assertLessEqual(len(trace["events"]), 2 * opt)
                        self.assertGreaterEqual(len(trace["events"]), opt)

    def test_suppressing_second_step_is_unbounded(self):
        for n in (1, 2, 16, 100):
            graph = Graph(range(n + 3), [(n + 1, n + 2)])
            demands = [(s, n) for s in range(n)]
            opt = minimum(offline(graph, demands, True, False).one_sided)
            self.assertEqual(opt.cost, 1)
            # Each separate forward empty probe resolves its current pair
            # before the shared reverse root would get its first event.
            conditional = simulate(graph, demands, True, False, "forward")
            self.assertEqual(len(conditional["events"]), n)
            self.assertTrue(all(e[6] is None and e[7] for e in conditional["events"]))
            paired = simulate(graph, demands, True, False, "paired")
            self.assertEqual(len(paired["events"]), 2)
            independent = simulate(graph, demands, True, False, "independent")
            self.assertEqual(len(independent["events"]), 2 * n)

    def test_changing_the_comparator_can_destroy_the_bound(self):
        # Both roots see the common hub first, but must scan k unrelated
        # neighbors and a list end before discovering the opposite endpoint.
        for k in (0, 1, 32):
            edges = [(1, 0), (0, 2)] + [(1, 3 + j) for j in range(k)] + [(k + 3 + j, 2) for j in range(k)]
            graph = Graph(range(2 * k + 3), edges)
            batch = offline(graph, [(1, 2)], True, False)
            self.assertEqual(minimum(batch.meeting).cost, 2)
            self.assertEqual(minimum(batch.one_sided).cost, k + 3)
            paired = simulate(graph, [(1, 2)], True, False, "paired")
            self.assertEqual(len(paired["events"]), 2 * (k + 3))

    def test_missing_predicate_star_and_no_seed_only_cycle(self):
        graph = Graph([1], [], predicate_known=False)
        for mode in STRATEGIES:
            trace = simulate(graph, [(1, 1), (2, 2), (1, 2)], False, False, mode)
            self.assertEqual(trace["events"], [])
            self.assertEqual([entry[-1] for entry in trace["decisions"]], [True, False, False])
        trace = simulate(Graph([1], []), [(1, 1)], True, False, "meeting")
        self.assertEqual(trace["decisions"], [[1, 1, 1, "exhaust", False]])
        self.assertEqual(len(trace["events"]), 2)

    def test_duplicate_rows_and_truncated_or_forged_events(self):
        graph = Graph(range(4), [(0, 1), (1, 2), (2, 3)])
        rows = [[0, 2], [0, 2], [2, 1], [1, 1]]
        metrics = assess(graph, dict(plus=False, inverse=False, pairs=rows), 0, False)
        self.assertTrue(all(m["demands"] == 3 and m["matches"] == 3 for m in metrics))
        for mode in STRATEGIES:
            trace = simulate(graph, [tuple(row) for row in rows], False, False, mode)
            self.assertEqual(assess(graph, trace, 0, True)[0]["strategy"], mode)
            for field in ("events", "zero", "decisions"):
                forged = copy.deepcopy(trace)
                forged[field].pop()
                with self.assertRaisesRegex(ValueError, field):
                    assess(graph, forged, 0, True)
            for key, value in ((0, False), (1, 5), (3, "?"), (4, 4), (5, True), (6, 4), (7, 0)):
                forged = copy.deepcopy(trace)
                forged["events"][0][key] = value
                with self.assertRaisesRegex(ValueError, "events"):
                    assess(graph, forged, 0, True)

    def test_limits_are_explicit(self):
        graph = Graph([0, 1], [(0, 1)])
        with self.assertRaisesRegex(LimitExceeded, "online_events"):
            simulate(graph, [(0, 1)], True, False, "paired", max_events=1)
        with self.assertRaisesRegex(LimitExceeded, "offline_events"):
            offline(graph, [(0, 1)], True, False, max_events=1)
        with self.assertRaisesRegex(LimitExceeded, "meeting_probes"):
            offline(graph, [(0, 1)], True, False, max_cells=0)
