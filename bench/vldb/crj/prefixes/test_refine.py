import unittest
from itertools import product

from ..oracle.cut import minimum
from ..oracle.graph import Graph, offline
from ..oracle.replay import simulate
from .refine import Budget, assess


class Bounds(unittest.TestCase):
    def test_all_graphs_and_both_directions(self):
        edges = list(product(range(3), repeat=2))
        checked = refined = 0
        for mask in range(512):
            graph = Graph(range(3), [e for i, e in enumerate(edges) if mask >> i & 1])
            for plus, inverse in product((False, True), repeat=2):
                demands = edges[mask % 9 :] + edges[: mask % 9]
                full = offline(graph, demands, plus, inverse)
                for policy, table in (("paired", full.one_sided), ("meeting", full.meeting)):
                    events = simulate(graph, demands, plus, inverse, policy)
                    cost = minimum(table).cost
                    answer = assess(graph, events)
                    self.assertTrue(answer["exact"])
                    self.assertEqual(answer["lower"], cost)
                    self.assertLessEqual(answer["initial"][0], cost)
                    self.assertGreaterEqual(answer["initial"][1], cost)
                    checked += 1
                    if answer["extra_events"]:
                        refined += 1
                        limited = assess(graph, events, Budget(extra_events=0))
                        self.assertFalse(limited["exact"])
                        self.assertIsNone(limited["ratio"])
                        self.assertEqual(limited["stopped"], "extra_events")
        self.assertEqual(checked, 4096)
        self.assertGreater(refined, 0)

    def test_empty_or_free(self):
        for demands in [[], [(0, 0), (5, 5), (1, 2)]]:
            graph = Graph(range(3), [], False)
            answer = assess(graph, simulate(graph, demands, False, False, "meeting"))
            self.assertEqual(answer["upper"], 0)
            self.assertIsNone(answer["ratio"])

    def test_bad_transcript(self):
        graph = Graph(range(3), [(0, 1), (1, 2)])
        trace = simulate(graph, [(0, 2)], True, False, "paired")
        trace["events"][0][-1] = 0
        with self.assertRaises(ValueError):
            assess(graph, trace)
