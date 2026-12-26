"""Exact controls against generated graphs, scalar cuts and adaptive interleavings."""
from fractions import Fraction as F
from math import isqrt
import unittest

from .exact import reveal, solve
from .family import Family
from .game import Arena, completion, ratios, thresholds
from .policy import run
from .report import measure


def degrees(graph):
    return {v: (len(graph.forward.get(v, ())), len(graph.reverse.get(v, ()))) for v in graph.nodes}


class Games(unittest.TestCase):
    def test_swaps_keep_all_degrees_and_initial_answers(self):
        for f in (Family(2, 1, 3), Family(3, 2, 7), Family(5, 7, 85)):
            graph, rows = f.instance()
            ordinary = reveal(graph, rows)
            self.assertEqual(ordinary, reveal(graph, rows, meeting=False))
            self.assertEqual((ordinary.events, ordinary.cells), (f.n * f.forward, f.cells))
            self.assertEqual(len(ordinary.words[-1]), f.short + 2 * ((f.n * f.forward + 1) // 2))
            for j in range(f.n):
                other, batch = f.instance(j)
                self.assertEqual(rows, batch)
                self.assertEqual(degrees(graph), degrees(other))
                alternate = reveal(other, batch)
                self.assertEqual(alternate, reveal(other, batch, meeting=False))
                self.assertEqual((alternate.events, alternate.cells), (f.short, f.short))
                for i, word in enumerate(ordinary.words):
                    current = alternate.words[i]
                    if i not in (f.n, j):
                        self.assertEqual(word, current)
                        continue
                    gate = f.reveal if i == f.n else f.gate
                    self.assertEqual(word[:gate - 1], current[:gate - 1])
                    self.assertNotEqual(word[gate - 1], current[gate - 1])
                self.assertEqual(len(alternate.words[j]), f.forward + f.short + 1)

    def test_every_cyclic_rank_and_abandoned_charge(self):
        f, arena = Family(5, 7, 85), Arena()
        for fault in range(f.n):
            graph, rows = f.instance(fault)
            for start in range(f.n):
                rank = (fault - start) % f.n + 1
                events = f.short + rank * f.gate
                cells = f.short + f.common + rank * 6
                exact = arena.cost(events, cells)
                accepted = run(f, graph, rows, start, arena, exact)
                refused = run(f, graph, rows, start, arena, exact - 1)
                self.assertTrue(accepted.complete)
                self.assertEqual((accepted.events, accepted.cells), (events, cells))
                self.assertFalse(refused.complete)
                self.assertEqual((refused.events, refused.cells), (events - 1, cells - 1))

    def test_all_actions_inside_each_information_set(self):
        cases = [
            (Family(2, 1, 3), Arena(), 4818),
            (Family(2, 1, 7), Arena(), 6834),
            (Family(2, 1, 19), Arena(0, 1), 17490),
            (Family(2, 1, 21), Arena(1, 0), 19938),
            (Family(3, 1, 9), Arena(1, 2), 137291),
        ]
        for f, arena, expected_states in cases:
            caps = thresholds(f, arena)
            limits = range(caps.offline - 1, caps.online + 1)
            worst, expected, success, states = solve(f, arena, limits)
            self.assertEqual(states, expected_states)
            self.assertEqual(worst, ratios(f).deterministic)
            self.assertEqual(expected, ratios(f).randomized)
            self.assertEqual(success, tuple(completion(f, arena, k).success for k in limits))
            self.assertEqual(measure(f, arena, limits)["successes"], dict(zip(limits, success, strict=True)))

    def test_equal_offline_capacity_on_all_graphs(self):
        result = measure(Family(5, 7, 85), Arena(), (169, 170, 212, 319, 320))
        self.assertEqual(result["capacities"], {"offline": 170, "online": 320})
        self.assertEqual(result["successes"], {169: 0, 170: F(1, 2), 212: F(5, 9), 319: F(5, 6), 320: 1})
        self.assertEqual(result["measured"], dict(
            events=F(34, 11), cells=F(46, 17), weighted=F(43, 17), reverse_trial=F(138, 55),
            forward_trial=F(38, 17), mixture=F(15749, 10520)))

    def test_analytic_scaling_distinguishes_tunings(self):
        def tuned(n, b):
            f = Family(n, n**3, 3)
            root = isqrt(1 + b * f.gate * f.cells)
            return Family(n, n**3, 1 + root + root % 2)

        n = 101
        first = (ratios(tuned(n, n)).deterministic - 1) ** 2 / n
        second = (ratios(tuned(n, (n + 1) // 2)).randomized - 1) ** 2 * 8 / (n + 1)
        for value in (first, second):
            self.assertLess(value, 1)
            self.assertGreater(value, F(99, 100))
        caps = thresholds(Family(5, 1001, 6049), Arena())
        self.assertGreater(F(caps.online, caps.offline), F(199, 100))
        self.assertLess(caps.online, 2 * caps.offline)

    def test_out_of_model_random_access_breaks_the_obstruction(self):
        f = Family(5, 7, 85)
        graph, rows = f.instance()
        x = rows[0][1]
        for _ in range((f.short - 3) // 2):
            x, = graph.reverse[x]
        # Grant the publicly fixed x a direct reverse seek. Its predecessor's
        # degree immediately identifies the cheaper plan on every graph.
        for j in (None, *range(f.n)):
            candidate, _ = f.instance(j)
            neighbor, = candidate.reverse[x]
            self.assertEqual(bool(candidate.reverse.get(neighbor)), j is None)

    def test_invalid_parameters(self):
        for args in ((True, 1, 3), (1, 1, 3), (2, 0, 3), (2, 1, 4)):
            with self.assertRaises(ValueError):
                Family(*args)
        for args in ((0, 0), (True, 1), (-1, 2)):
            with self.assertRaises(ValueError):
                Arena(*args)
        with self.assertRaises(ValueError):
            Family(2, 1, 3).instance(2)
        with self.assertRaises(ValueError):
            solve(Family(8, 1, 3), Arena(), ())
