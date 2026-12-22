"""Independent partition and spending checks including declining balances and complementarity."""
from itertools import accumulate, product
import unittest

from aligned_groups import counts
from alignment_exhaustive import legal
from credit import (BYTES, KINDS, VECTORS, Opening, Problem, constrained, cost, curve, deficits,
                    dynamic, greedy, latest, minimum, watermark)


def sample(menus, balances, reserve=0):
    leases = (64, 96, 73)
    ops = tuple(Opening(i, leases[i], m) for i, m in enumerate(menus) if m is not None)
    return Problem(96, tuple(balances), reserve, ops)


def enumerate_routes(instance):
    choices = [range(len(p.menu)) for p in instance.openings]
    plans = []
    for path in product(*choices):
        spent = [0] * len(instance.credit)
        d = v = room = 0
        peak = instance.peak
        for op, delta in zip(instance.openings, path, strict=True):
            spent[op.at] = delta
            value = op.menu[delta]
            d += value
            v += int(value > 0) + (value == 4)
            size = (3 if value == 3 else 2 if value else 0) * 16
            room = max(room, size)
            peak = max(peak, op.held + size)
        spent[-1] += instance.reserve
        if all(price <= cap for price, cap in zip(accumulate(spent), instance.credit, strict=True)):
            plans.append((d, v, peak, room))
    return plans


class PrefixSpending(unittest.TestCase):
    def test_matching_credit_is_insufficient_for_later_virtual_withdrawal(self):
        case = sample([(2, 0), None, None], [2, 0, 1], 1)
        self.assertEqual(greedy(case, 1), [1])
        self.assertEqual(deficits(case, [1]), [(1, 1), (2, 1)])
        self.assertEqual(latest(case)[1], [0])
        self.assertEqual(minimum(case, False), (32, (1, 1)))
        self.assertEqual(minimum(case, True), (96, None))

    def test_fully_causal_half_gain_and_one_late_reserve(self):
        plain = sample([(2, 0), (4, 0)], [2, 2], 1)
        self.assertEqual(cost(plain, greedy(plain, 1)).descriptors, 4)
        self.assertEqual(cost(plain, latest(plain)[1]).descriptors, 2)
        late = sample([(2, 0), None], [1, 2], 1)
        self.assertEqual(greedy(late, 1), [0])
        self.assertEqual(latest(late)[1], [1])

    def test_combined_peak_can_force_an_inferior_descriptor_total(self):
        case = sample([(4, 0), (2, 0)], [1, 1])
        self.assertEqual(minimum(case, True), (96, None))
        self.assertEqual(minimum(case, False), (32, (1, 1)))
        self.assertEqual(cost(case, latest(case)[1]), (2, 1, 128, 32))
        self.assertEqual(cost(case, constrained(case, 96)), (4, 2, 96, 32))

    def test_pair_spending_moves_to_the_later_opening(self):
        pair = (3, 2, 0)
        case = sample([pair, pair], [1, 2])
        self.assertEqual(latest(case), ((0, 0, 2), [0, 2]))
        self.assertEqual(minimum(case, True), (112, (1, 1)))
        self.assertEqual(minimum(case, False), (32, (0, 1)))
        self.assertEqual(cost(case, constrained(case, 112)), (3, 1, 112, 48))
        with self.assertRaises(ValueError):
            constrained(case, 111)

    def test_malformed_inputs(self):
        for case in [sample([(2, 0)], [0], 1), sample([(4, 3, 0)], [1]),
                     sample([(0,), (2, 0)], [1]), sample([None], [-1]),
                     sample([(False,)], [0])]:
            with self.assertRaises(ValueError):
                case.validate()

    def test_small_feasible_frame_partitions(self):
        observed = set()
        for n in range(1, 6):
            for widths in product((1, 2), repeat=n):
                axis = list(accumulate(widths, initial=0))
                for cap in range(max(widths), sum(widths) + 1):
                    partitions = list(legal(axis, cap))
                    for a in range(n):
                        for b in range(a + 1, n + 1):
                            q = counts(axis, (0, a, b, n), cap)
                            prices = curve(q)
                            observed.add(prices)
                            if q.left + q.right <= q.total:
                                self.assertNotEqual(prices[0], 3)
                            choices = []
                            for candidate in partitions:
                                dims = [1 + (i < a < j) + (i < b < j) for i, j in candidate]
                                mixed = [x for x in dims if x > 1]
                                choices.append((len(candidate), (sum(mixed), len(mixed),
                                                                16 * max(mixed, default=0))))
                            for delta, price in enumerate(prices):
                                cells = [x for nread, x in choices if nread <= q.total + delta]
                                self.assertEqual(tuple(map(min, zip(*cells, strict=True))),
                                                 (price, VECTORS[price], BYTES[price]))
        self.assertEqual(observed, set(KINDS))

    def test_all_three_event_budgets(self):
        for menus in product(KINDS, repeat=3):
            for credits in product(range(4), repeat=3):
                for reserve in range(1 + min(1, credits[-1])):
                    case = sample(menus, credits, reserve)
                    plans = enumerate_routes(case)
                    d, v, peak, scratch = map(min, zip(*plans, strict=True))
                    self.assertEqual(dynamic(case), (d, v, peak, scratch))
                    self.assertEqual(cost(case, latest(case)[1])[:2], (d, v))
                    self.assertEqual(minimum(case, True)[0], peak)
                    self.assertEqual(minimum(case, False)[0], scratch)
                    self.assertEqual(watermark(case, True), peak)
                    self.assertEqual(watermark(case, False), scratch)
                    constrained_plans = [(a, b) for a, b, m, _ in plans if m == peak]
                    self.assertEqual(cost(case, constrained(case, peak))[:2],
                                     tuple(map(min, zip(*constrained_plans, strict=True))))
