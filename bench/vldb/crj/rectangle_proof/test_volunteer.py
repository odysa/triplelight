"""Exact lottery checks independent of the price recursion."""
from collections import Counter
from fractions import Fraction as F
from itertools import combinations, product
from math import comb
import unittest

from .elections import Election, SEEDED
from .rank_shapes import laggard
from .ranked import evaluate
from .slot_checks import Grid
from .volunteer import continuous, finite, staged, volunteer


def _marks(sizes, tau):
    options = []
    for n in sizes:
        old = F(0)
        intervals = []
        for x in range(1, n + 1):
            p = volunteer(x, tau)
            if old != p:
                intervals.append((x, p - old))
            old = p
        intervals.append((n + 1, 1 - old))
        options.append(intervals)
    yield from product(*options)


def _bill(windows, width, *, thresholds=None, positions=()):
    chosen, sampled, counts = set(), set(), Counter()
    cursor = cost = 0
    for batch, opportunities in windows:
        for rank in batch:
            if rank is not None:
                counts[rank] += 1
                if cursor in positions or thresholds and counts[rank] == thresholds[rank - 1]:
                    sampled.add(rank)
            cursor += 1
        for rank in sorted(sampled):
            if len(chosen) < width:
                chosen.add(rank)
        cost += sum(c for r, c in opportunities.items() if r not in chosen)
    return cost


class Lottery(unittest.TestCase):
    def test_fixed_opportunities(self):
        for width in (1, 2, 3):
            oracle = Election("price")
            oracle.begin(11, width)
            batches = [(1, 2, 1), (3, 2), (1, 3), (None, 3, 4), (4,)]
            supports = Counter()
            for row, batch in enumerate(batches):
                for rank in batch:
                    if rank is not None:
                        supports[rank] += 1
                    oracle.consume(rank)
                oracle.resolve()
                for rank in supports:
                    oracle.missed(row, rank)
            oracle.validate()
            targets = [supports[i] for i in range(1, 5)]
            cost = F(0)
            for outcomes in _marks(targets, oracle.threshold):
                weight = F(1)
                for _, probability in outcomes:
                    weight *= probability
                marks = [v for v, _ in outcomes]
                cost += weight * _bill(oracle.windows, width, thresholds=marks)
            self.assertEqual(cost, oracle.cost)
            draws = combinations(range(11), width)
            spent = sum(_bill(oracle.windows, width, positions=t) for t in draws)
            self.assertEqual(F(spent, comb(11, width)), oracle.uniform)

    def test_sampled_prices_are_replayed(self):
        fixture = Grid(laggard(12, 3))
        reference = Election("price")
        actual = fixture.measure("reset", width=2, election=reference)
        self.assertEqual(actual["rank_jumps"], 34)
        for seed, mode in product(range(8), SEEDED):
            direct = Election(mode, seed=seed)
            row = fixture.measure("reset", width=2, election=direct)
            predicted = Election(mode, seed=seed)
            self.assertEqual(reference.reprice(predicted), row["rank_jumps"])
            self.assertEqual(direct.bits, predicted.bits)

    def test_weighted_replay_and_checked_overflow(self):
        inputs = laggard(12, 3)
        grid = Grid(inputs)
        graph, left, right = inputs[0]
        rows = [(s, 1 + i % 5) for i, (s, _) in enumerate(left)]
        cols = [(t, 1 + j % 7) for j, (t, _) in enumerate(right)]
        expected = sum(x * y for s, x in rows for t, y in cols if t in grid.closure[s])
        events, decisions = [], []
        weighted = evaluate(graph, rows, cols, guard="dense", trace=events, decisions=decisions)
        self.assertEqual(weighted.count, expected)
        self.assertEqual((events, decisions), (grid.events, grid.visits))
        for mode in SEEDED:
            grid.measure("reset", width=2, election=Election(mode))
        rows[-1] = rows[-1][0], 1 << 63
        refused = evaluate(graph, rows, cols, guard="dense")
        self.assertEqual(refused.failure, "overflow")
        self.assertIsNone(refused.count)

    def test_safe_grants_at_every_prefix(self):
        for seed, width, name in product(range(32), (1, 3, 8), ("offers", "positions")):
            plain = Election(name, seed=seed).begin(50, width)
            extra = Election(name + "+", seed=seed).begin(50, width)
            for i in range(50):
                rank = None if i % 13 == 0 else (7 * i + seed) % (width + 2) + 1
                for rule in (plain, extra):
                    rule.consume(rank)
                    rule.resolve()
                self.assertLessEqual(plain.bits.keys(), extra.bits.keys())

    def test_finite_price(self):
        w = 31
        scale = F(13, 10)
        value, support, rivals = finite(128, w, 128 * scale / (4 * w))
        self.assertEqual((support, rivals), (6, 41))
        self.assertLess(value, F(1364, 1000))
        lo, hi, witness = continuous(w, scale, 17)
        self.assertEqual(witness[0], 49)
        self.assertGreater(4 * w * lo, F(135428, 100000))
        self.assertLess(4 * w * hi, F(135429, 100000))

    def test_online_information_loss(self):
        for width in range(2, 40):
            population = 10 * width + 2
            lower = staged(width, 2 * width, 5, 2)
            self.assertGreater(lower, F(population, 4 * width))


if __name__ == "__main__":
    unittest.main()
