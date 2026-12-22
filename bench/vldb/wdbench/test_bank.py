"""Tiny weighted fallback schedules, adversarial withdrawals and temporary allocation phases."""
from itertools import accumulate, product
import unittest

from bank import Quote, quote
from bank_phases import FULL, guaranteed_bypass, longest, optimize, requests
from credit import Opening, Problem


def objective(plan):
    return tuple(plan["bill"][:3])


def exhaustive(quote):
    costs = []
    for path in product((False, True), repeat=len(quote.price)):
        ledger = quote.account(path)
        if not ledger["deficits"]:
            costs.append(objective(ledger))
    return min(costs)


def partitions(reqs, limit):
    for mask in range(1 << (len(reqs)-1)):
        indices = [0] + [i for i in range(1, len(reqs)) if mask & (1 << (i - 1))] + [len(reqs)]
        count = volume = peak = 0
        for lo, hi in zip(indices, indices[1:]):
            temp = max(row.temporary for row in reqs[lo:hi])
            views = max(row.table for row in reqs[lo:hi])
            count += int(bool(temp))
            volume += temp
            peak = max(peak, temp + views)
        if peak <= limit:
            yield count, volume, peak


class Payments(unittest.TestCase):
    def test_safety_and_the_width_lower_bound(self):
        op = Opening(0, 4096 - 31, (2, 0))
        case = quote(Problem(4096, (2, 0, 1), 1, (op,)), 4096, 696)
        self.assertEqual((case.volume, case.price), ((3369,), (1,)))
        self.assertEqual(case.account(case.causal("protected"))["bill"].copied, 3369)
        self.assertEqual(case.account(case.causal("greedy"))["deficits"], [(1, 1), (2, 1)])
        later = case._replace(problem=case.problem._replace(credit=(2, 2, 2)))
        self.assertEqual(later.account(later.solve())["bill"].copied, 0)
        self.assertEqual(later.causal("protected"), case.causal("protected"))

    def test_pair_cost_is_not_unit_price(self):
        ops = tuple(Opening(i, 4096, cost) for i, cost in enumerate(((4, 2, 0), (2, 0), (2, 0))))
        case = quote(Problem(4096, (3, 3, 3), 1, ops), 4096, 696)
        self.assertEqual(case.causal("greedy"), [True, False, False])
        self.assertEqual(case.solve(), [False, True, True])

    def test_exact_schedules_on_three_openings(self):
        choices = [((0,), 0), ((2, 0), 1), ((3, 2, 0), 1), ((3, 2, 0), 2), ((4, 0), 1)]
        for sequence in product(choices, repeat=3):
            ops = tuple(Opening(i, 256 + i, row[0]) for i, row in enumerate(sequence))
            for credit in product(range(4), repeat=3):
                problem = Problem(258, credit, int(bool(credit[-1])), ops)
                case = Quote(problem, (1, 4, 3), tuple(row[1] for row in sequence))
                for q in (case, case.robust()):
                    winner = q.account(q.solve())
                    self.assertEqual(winner["deficits"], [])
                    self.assertEqual(objective(winner), exhaustive(q))
                    self.assertFalse(q.account(q.causal("keep"))["deficits"])
                self.assertFalse(case.account(case.causal("protected"))["deficits"])


class PhaseCosts(unittest.TestCase):
    def test_three_allocations_may_be_needed(self):
        # Each pure temporary call occupies 123 bytes. The central group
        # bypasses 59 bytes and can afford its 32-byte vector separately.
        axis = (0, 123, 182, 241, 364)
        parts = tuple(requests(axis, (0, 2, 3, 4), 123, "forward"))
        self.assertEqual(longest(parts, 123)[:3], (3, 305, 123))
        self.assertEqual(optimize(parts, 123)[:3], (3, 305, 123))

    def test_single_terminal_frame_may_be_too_short(self):
        axis = (0, 59, 86)
        parts = tuple(requests(axis, (0, 1, 2, 2), 86, "aligned"))
        self.assertEqual(parts[0], (59, 2, 27))
        self.assertIsNone(optimize(parts, 86))
        self.assertIsNone(longest(parts, 86))
        self.assertEqual(guaranteed_bypass(27), 27)

    def test_all_small_allocations(self):
        for n in range(1, 5):
            for before in product((59, 91, 123), repeat=n - 1):
                for last in (27, 34, 59, 91):
                    widths = before + (last,)
                    axis = tuple(accumulate(widths, initial=0))
                    caps = {y-x for x in axis for y in axis if y-x >= max(widths)}
                    for a in range(n):
                        for b in range(a+1, n+1):
                            bypass = guaranteed_bypass(axis[b]-axis[a])
                            for cap in caps:
                                for method in ("forward", "aligned"):
                                    reqs = tuple(requests(axis, (0, a, b, n), cap, method))
                                    for row in reqs:
                                        if row.descriptors:
                                            self.assertGreaterEqual(row.bypass, bypass)
                                    brute = min(partitions(reqs, cap), default=None)
                                    greedy = longest(reqs, cap)
                                    exact = optimize(reqs, cap)
                                    if brute is None:
                                        self.assertLess(bypass, FULL)
                                        self.assertIsNone(greedy)
                                        self.assertIsNone(exact)
                                    else:
                                        self.assertLessEqual(brute[0], 3)
                                        self.assertEqual(greedy.allocations, brute[0])
                                        self.assertEqual(exact[:3], brute)
