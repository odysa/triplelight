"""Independent tiny decision trees and mutations of the game certificates."""
from fractions import Fraction as F
from itertools import permutations
import json
import unittest

from . import group_basis, group_columns, group_random as games, group_random_report as report


def placements(game, order):
    """Play each hidden location directly, visiting mandatory labels one at a time."""
    positive = [[g, True] for g, n in enumerate(game.counts) for _ in range(n)]
    negative = [[g, False] for g, n in enumerate(game.counts) for _ in range(game.width-n)]
    labels = positive+negative

    def charge(probes, hidden):
        pending = [len(negative), len(positive)]
        cost = 0
        last = -1
        for i in probes:
            g, sign = labels[i]
            if game.charged:
                if g < last:
                    raise ValueError("word order changed")
                cost += g-last
                last = g
            cost += 1
            pending[sign] -= 1
            if i == hidden or 0 in pending:
                return cost
        raise AssertionError("no decision")

    mandatory = list(range(len(positive), len(labels)))
    sequence = list(order)+mandatory
    if game.charged:
        sequence.sort(key=lambda i: labels[i][0])
    old = range(len(positive))
    return [charge(sequence, i)-charge(old, i) for i in range(len(labels))]


class RandomizedRegret(unittest.TestCase):
    def test_all_tiny_probe_orders_and_nonuniform_adversaries(self):
        for charged in (False, True):
            game = games.Game(5, (4, 3), 2, charged)
            group = [i for i, _, _ in game.labels()]
            orders = [seq for n in range(3) for seq in permutations(range(7), n)
                      if not charged or [group[i] for i in seq] == sorted(group[i] for i in seq)]
            table = [placements(game, seq) for seq in orders]
            expected = max(F(sum(col), len(orders)) for col in zip(*table, strict=True))
            law = [(F(1, len(orders)), seq) for seq in orders]
            self.assertEqual(games.review(game, law)[:2], (expected, max(map(max, table))))
            for weights in ([7], [1, 9, 4], [6, 2, 3, 9, 1, 6, 3], [F(3, 5)]*7):
                best = min(sum(w*x for w, x in zip(weights, row)) for row in table)
                self.assertEqual(games.dual(game, weights), F(best, sum(weights)))

    def test_marginals_and_rank_reversal(self):
        masses = [F(3, 4), F(1, 4), F(1, 2), F(1, 2)]
        law = list(games.systematic(masses, reverse=True))
        self.assertTrue(all(len(set(ids)) == len(ids) == 2 for _, ids in law))
        for i, p in enumerate(masses):
            self.assertEqual(sum(w for w, seq in law if i in seq), p)
            self.assertEqual(sum(w*(seq.index(i)+1) for w, seq in law if i in seq), p*F(3, 2))

    def test_nonbinding_64_label_case_is_not_a_randomization_witness(self):
        with self.assertRaises(ValueError):
            report.panel(2)
        with self.assertRaises(ValueError):
            report.panel(2, False)

    def test_known_pure_and_mixed_values_reconstructed_without_discovery(self):
        orders = json.loads((report.DIRECTORY / "orders.json").read_bytes())
        for m, value in [(4, F(1740103, 39453)), (6, F(42536, 645))]:
            case = report.panel(m)
            result = group_basis.certificate(case, orders[str(m)])
            self.assertEqual(result[:2], (value, value))
        result = group_columns.discover(report.panel(4), 2000)
        self.assertEqual(group_basis.certificate(report.panel(4), result)[:2], (F(1740103, 39453),)*2)

    def test_duplicate_order_or_budget_violation_is_rejected(self):
        case = report.panel(4)
        orders = json.loads((report.DIRECTORY / "orders.json").read_bytes())["4"]
        for mutation in ([1, 1], [True], [1, 2, 3, 4], [16, 0], orders[1]):
            with self.assertRaises(ValueError):
                group_basis.certificate(case, [mutation, *orders[1:]])
        for law in ([(F(1), (16, 0))], [(F(1, 2), (1,))], [(F(1), (1, 1))]):
            with self.assertRaises(ValueError):
                games.review(case, law)
