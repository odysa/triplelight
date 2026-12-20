"""Fast regression checks. The full finite censuses run separately."""
from itertools import combinations, product
from unittest import TestCase

from ..oracle.cut import Allocation, Certificate, FREE
from .exhaustive import check_order
from .graphs import examples, fresh_example, fresh_family, lag_twins
from .oracles import Schedule, _cover
from .sorted_lists import Graph


class OfflineTests(TestCase):
    def test_matching_all_three_by_three(self):
        edges = list(product(range(3), repeat=2))
        vertices = [set(part) for i in range(7) for part in combinations(range(6), i)]
        for mask in range(512):
            graph = {(s, t) for i, (s, t) in enumerate(edges) if mask >> i & 1}
            used = next(v for v in vertices if all(s in v or t + 3 in v for s, t in graph))
            a, b = _cover(graph)
            self.assertEqual(len(a) + len(b), len(used))

    def test_free_duplicate_and_role_separation(self):
        edge = Certificate.witnesses(1, 1)
        for demands in ([], [(0, 0, FREE)] * 3, [(0, 0, edge)] * 3):
            schedule = Schedule(demands)
            optimum = schedule.terminal()
            self.assertEqual(schedule.replay(advice=optimum.plan), optimum.plan)
            self.assertEqual(schedule.clipped(1).cost, optimum.plan.cost)
            self.assertEqual(schedule.clipped(0), schedule.eager)
            self.assertEqual(optimum.matching, int(schedule.eager.cost > 0))

    def test_no_borrowing_later_progress(self):
        graph = Graph(range(5), [(0, 4), (1, 4)])
        schedule = graph.schedule([(1, 4), (2, 4), (3, 4)], True)
        wrong = Allocation({1: 0, 2: 1, 3: 1}, {4: 2})
        # This cheaper plan passes every final check. The first deadline only has reverse rank 1.
        wrong.check({(d.source, d.target): d.test for d in schedule.deadlines})
        self.assertEqual(schedule.terminal().plan.cost, wrong.cost + 1)
        with self.assertRaises(ArithmeticError):
            schedule.check(wrong)

    def test_all_lag_limits(self):
        test = Certificate.witnesses(1, 11)
        schedule = Schedule((s, 0, test) for s in range(8))
        for gap in range(12):
            self.assertEqual(schedule.clipped(gap).cost, 8 + max(0, 8 - gap))
        self.assertEqual(schedule.clipped().cost, 8)
        with self.assertRaises(ValueError):
            schedule.clipped(-1)

    def test_every_comparator_can_be_strict(self):
        rows = ((0, 0, 0, 0), (2, 0, 0, 0), (3, 3, 3, 0), (1, 1, 0, 0))
        result = check_order(rows, (0, 3, 1, 2), 4)
        self.assertTrue(result["strict_chain"])
        self.assertEqual((result["arbitrary_lag"], result["terminal"], result["worst_online"]), (5, 6, 7))


class GraphTests(TestCase):
    def test_unobserved_step_is_not_proof(self):
        # The first paid event is identical, and the next answer depends on the unpaid one.
        for predecessor, expected in [(0, True), (2, False)]:
            graph = Graph(range(5), [(3, 4), (predecessor, 4)])
            self.assertIs(graph._answer(3, 4, 1, 0, True), True)
            self.assertIsNone(graph._answer(0, 4, 0, 0, True))
            self.assertIs(4 in graph.reach[0], expected)
            graph.compare([(3, 4), (0, 4)])

    def test_fence_cannot_hide_exhaustion_or_meeting(self):
        loop = Graph(range(5), [(4, 4)])
        self.assertFalse(loop.r[4].excludes(1, 2, 0, set(), True))
        self.assertIs(loop._answer(0, 4, 0, 2, True), False)
        loop.compare([(s, 4) for s in (0, 1, 2)])
        meet = Graph(range(4), [(0, 2), (1, 3), (2, 3)])
        self.assertTrue(meet.r[3].excludes(1, 2, 0, {2}, False))
        self.assertFalse(meet.r[3].excludes(1, 2, 0, {2}, True))
        self.assertIsNone(meet._answer(0, 3, 1, 1, True))
        self.assertIs(meet._answer(0, 3, 1, 2, True), True)

    def test_sorted_examples(self):
        for n in (3, 7, 13):
            cases = examples(n)
            star = cases["empty_sources"]
            self.assertEqual((star["opt"], star["fenced"], star["terminal"]), (n, n + 1, 2 * n - 1))
            self.assertEqual(star["max_lag"], n - 1)
            self.assertEqual(cases["out_star"]["forward"], n)
            gap = cases["early_meeting"]
            self.assertEqual((gap["opt"], gap["arbitrary_lag"]), (n + 1, 2 * n))
            self.assertEqual(sorted((c["forward"], c["reverse"]) for c in cases["twins"]), [(1, 2), (2, 1)])

    def test_local_randomness_can_lose(self):
        for meet in (False, True):
            case = fresh_example(meet)
            self.assertEqual(case["fresh_sum_16"], 76)
            self.assertEqual(case["forward"] + case["reverse"], 3 * case["terminal"])
        family = fresh_family(5)
        self.assertEqual(family["costs"]["terminal"], 5)
        self.assertEqual(family["fresh_sum"], 5 * (2 * 32 - 1))

    def test_randomized_lag_bound_is_tight(self):
        for h in range(1, 6):
            witness = lag_twins(h)
            self.assertEqual(witness["forward"], [2 * h - 1, 2 * h])
            self.assertEqual(witness["reverse"], [2 * h, 2 * h - 1])
