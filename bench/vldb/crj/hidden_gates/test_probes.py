"""Independent graph, full game-tree and reduced-action checks."""
from fractions import Fraction as F
from itertools import permutations, product
from math import isqrt
import unittest

from .advice_report import check
from .exact import advised, reveal
from .family import Family
from .game import ratios
from .pool import gate, solve
from .probes import instance
from .rotations import lottery


def signature(graph):
    return {v: (tuple(graph.forward.get(v, ())), tuple(graph.reverse.get(v, ()))) for v in graph.nodes}


class Probes(unittest.TestCase):
    def test_every_label_probe_separates_at_most_one_fault(self):
        f = Family(8, 1, 31)
        ordinary = instance(f)
        reference = reveal(ordinary.graph, ordinary.rows)
        records = signature(ordinary.graph)
        seen = set()
        for i in range(f.n):
            other = instance(f, i)
            self.assertEqual((other.gates, other.tips, other.rows), (ordinary.gates, ordinary.tips, ordinary.rows))
            data = signature(other.graph)
            self.assertEqual(data.keys(), records.keys())
            affected = {v for v in data if data[v] != records[v]}
            self.assertEqual(len(affected), 8)
            self.assertTrue(seen.isdisjoint(affected))
            for v in affected:
                self.assertEqual(tuple(map(len, data[v])), tuple(map(len, records[v])))
            seen.update(affected)

            fault = reveal(other.graph, other.rows)
            self.assertEqual((fault.events, fault.cells), (f.short, f.short))
            for j in range(f.n + 1):
                x, y = reference.words[j], fault.words[j]
                if j not in (f.n, i):
                    self.assertEqual(x, y)
                    continue
                step = gate(f, i + 1) if j == f.n else f.gate
                self.assertEqual(x[:step - 1], y[:step - 1])
                self.assertNotEqual(x[step - 1], y[step - 1])

    def test_every_adaptive_probe_and_paid_action(self):
        for length, b, total in ((7, 0, 7509), (7, 1, 16233), (7, 2, 24390), (15, 1, 31713)):
            f = Family(2, 1, length)
            result = check(f, b)
            worst, expected, states = advised(f, b, result["prior"])
            self.assertEqual((worst, expected, states), (result["deterministic"], result["randomized"], total))

    def test_endpoint_mixture_can_lose(self):
        f = Family(2, 1, 7)
        self.assertEqual(ratios(f).randomized, F(718, 583))
        result = solve(f, 0)
        self.assertEqual(result.randomized, F(11, 9))
        self.assertEqual(result.prior, (F(38, 45), F(7, 405), F(56, 405)))
        probabilities = {plan.reverse: weight for weight, plan in lottery(f, result)}
        self.assertEqual(probabilities, {2: F(67, 81), 1: F(7, 81), 0: F(7, 81)})

    def test_all_reduced_adversarial_actions(self):
        for n, h, offset in product(range(2, 6), (1, 4), (0, 2, 6, 40)):
            f = Family(n, h, 4 * n - 1 + offset)
            g = F(f.gate, f.short)
            for b in range(n + 1):
                result = solve(f, b)
                ordinary, *prior = result.prior
                for r in range(n - b + 1):
                    base = ordinary * F(gate(f, r), f.cells)
                    for order in permutations(range(r, n), n - b - r):
                        lower = base + g * sum(rank * prior[j] for rank, j in enumerate(order, 1))
                        self.assertGreaterEqual(1 + lower, result.randomized)

                costs = [F(0)] * (n + 1)
                for w, action in lottery(f, result):
                    costs[0] += w * F(gate(f, action.reverse), f.cells)
                    for rank, i in enumerate(action.order, 1):
                        costs[i + 1] += w * g * rank
                self.assertEqual(set(costs), {result.randomized - 1})

    def test_paid_replay_including_partial_and_full_pools(self):
        self.assertEqual(check(Family(5, 7, 85), 2)["randomized"], F(3217, 2587))
        self.assertEqual(check(Family(8, 1, 31), 2)["randomized"], F(11243, 9533))

    def test_fixed_fraction_of_list_hints(self):
        n, b = 128, 32
        t = n - b
        base = Family(n, n**3, 4 * n - 1)
        root = isqrt(base.gate * base.cells * t * (t + 1) // (2 * n))
        f = Family(n, base.h, root + 1 - root % 2)
        result = solve(f, b)
        a, z = F(gate(f, t), f.cells), F(f.gate * t * (t + 1), 2 * n * f.short)
        self.assertEqual(result.randomized, 1 + a * z / (a + z))
        self.assertEqual(len(set(result.q[1:-1])), 1)
        self.assertGreater(result.randomized, 4)

    def test_invalid_parameters(self):
        f = Family(2, 1, 7)
        for bad in (-1, 0.5, 2, True):
            with self.assertRaises(ValueError):
                instance(f, bad)
        for bad in (-1, 0.5, 3, True):
            with self.assertRaises(ValueError):
                solve(f, bad)
            with self.assertRaises(ValueError):
                advised(f, bad, (1, 0, 0))
        for prior in ((1,), (2, -1, 0), (1, 1, 0)):
            with self.assertRaises(ValueError):
                advised(f, 1, prior)
        with self.assertRaises(ValueError):
            solve(Family(2, 1, 5), 1)
