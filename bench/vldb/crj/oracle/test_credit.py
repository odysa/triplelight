"""Verify credited factor counts against closure and every shared-cursor purchase."""
from fractions import Fraction
from itertools import product
import random
import unittest

from .credit import breakpoints, credited_count
from .credit_bound import instance, verify
from .cut import Certificate, FREE, minimum
from .graph import Graph, complete, offline
from .rectangle import weights
from .rectangle_cut import minimum_rectangle
from .test_replay import transitive


def explicit(graph, left, right, anchor, plus, inverse):
    """Expanded reference with every possible shared prefix and explicit negative pairs."""
    forward, reverse = graph.orient(inverse)
    shared = complete(anchor, forward, 20_000)
    fixed = {t: complete(t, reverse, 20_000).arrivals.get(anchor) for t in right}
    base = offline(graph, product(left, right), plus, inverse).one_sided
    for length in range(shared.length + 1):
        costs = {}
        for (s, t), original in base.items():
            if t == anchor or shared.arrivals.get(t, shared.length + 1) <= length:
                cert = FREE
            elif fixed[t] is not None:
                cert = Certificate.witnesses(original.points[-1][0], min(original.points[0][1], fixed[t]))
            else:
                cert = original
            costs[s, t] = cert
        yield length + minimum(costs).cost, costs


class FixedSource(unittest.TestCase):
    def check(self, graph, left, right, anchor, plus, inverse):
        options = dict(plus=plus, inverse=inverse)
        sources, targets = weights(left), weights(right)
        closure = transitive(graph.nodes, [(s, t) for s, row in graph.orient(inverse)[0].items() for t in row])
        expected = sum(sources[s] * targets[t] for s in sources for t in targets if (s, t) in closure or
                       (not plus and s == t and s in graph.nodes))
        plans = {p.shared: p for p in breakpoints(graph, sources, targets, anchor, **options)}
        all_costs = []
        for length, (cost, certs) in enumerate(explicit(graph, sources, targets, anchor, **options)):
            all_costs.append(cost)
            if length in plans:
                plan = plans[length]
                self.assertEqual(plan.cost, cost)
                for (s, t), cert in certs.items():
                    self.assertTrue(cert.decided(plan.forward[s], plan.reverse[t]))
        self.assertEqual(min(p.cost for p in plans.values()), min(all_costs))
        schedules = [(0, False, False), (1, False, True), (1, True, True), (1, False, False),
                     (1, True, False), (Fraction(2, 3), True, False), (Fraction(1, 4), False, False),
                     (Fraction(5, 2), False, False)]
        for rate, frontload, lockstep in schedules:
            for matching in (False, True):
                trial = credited_count(graph, left, right, anchor, rate=rate, frontload=frontload,
                                       matching=matching, lockstep=lockstep, **options)
                self.assertEqual(trial.count, expected)
                self.assertLessEqual(trial.fixed_count + trial.shared_count + trial.reverse_count, expected)
                self.assertLessEqual(min(all_costs) if rate else all_costs[0], trial.work)
                self.assertLessEqual(trial.work, (2 + rate) * all_costs[0])
                self.assertLessEqual(trial.scanned, trial.work)
                if rate:
                    p, q = rate.numerator, rate.denominator
                    priced = min(p * (plan.cost - z) + q * z for z, plan in plans.items())
                    self.assertLessEqual(trial.work * p * q, (2 * q + p) * priced)

    def test_three_vertex_graphs_all_anchors_and_orientations(self):
        arcs = list(product(range(3), repeat=2))
        for mask in range(512):
            g = Graph(range(4), [e for j, e in enumerate(arcs) if mask >> j & 1])
            for a, plus, inverse in product(range(3), (False, True), (False, True)):
                members = g.orient(inverse)[1].get(a, [])
                if members:
                    self.check(g, members + members[:1], [2, 0, 0, 3, 1, 4], a, plus, inverse)

    def test_partial_factors_weighted_retirement_and_cycles(self):
        rng = random.Random(5503)
        for _ in range(100):
            nodes = range(9)
            arcs = [e for e in product(nodes, repeat=2) if rng.randrange(5) == 0]
            g = Graph(nodes, arcs)
            inverse = bool(rng.getrandbits(1))
            a = rng.randrange(9)
            left = {s: rng.randrange(1, 11) for s in g.orient(inverse)[1].get(a, ()) if rng.randrange(3)}
            right = {rng.randrange(10): rng.randrange(1, 11) for _ in range(8)}
            self.check(g, left, right, a, bool(rng.getrandbits(1)), inverse)

    def test_earlier_paid_column_in_same_row_is_not_paid_twice(self):
        # If A precedes s in target 1's reverse list, the first pivot
        # settles the whole column. Otherwise only the current row pays it.
        for s, a, reverse, shared in [(4, 3, 50, 0), (3, 4, 0, 35)]:
            g = Graph(range(7), [(s, a), (5, a), (s, 1), (a, 0), (a, 1), (6, 2)])
            replay = credited_count(g, {s: 3, 5: 7}, {1: 5, 2: 2}, a)
            self.assertEqual((replay.reverse_count, replay.shared_count, replay.count), (reverse, shared, 50))

    def test_fixed_self_edge_proves_nonempty_cycle(self):
        g = Graph(range(2), [(1, 1), (0, 1)])
        replay = credited_count(g, [0, 1, 1], [1, 1], 1)
        self.assertEqual((replay.work, replay.fixed_count, replay.count), (0, 6, 6))

    def test_source_witness_must_be_a_fact_in_the_same_orientation(self):
        g = Graph(range(3), [(0, 1), (1, 2)])
        for source, inverse in [(0, True), (2, False), (1, False)]:
            with self.assertRaises(ValueError):
                credited_count(g, [source], [2], 1, inverse=inverse)
            with self.assertRaises(ValueError):
                list(breakpoints(g, [source], [2], 1, inverse=inverse))
        with self.assertRaises(ValueError):
            minimum_rectangle(g, [0], [2], source_credit=True)
        with self.assertRaises(ValueError):
            credited_count(g, [0], [2], 1, rate=0, frontload=True)
        for bad in [-1, True, 0.5]:
            with self.assertRaises(ValueError):
                credited_count(g, [0], [2], 1, rate=bad)

    def test_nonunit_continuation_price_and_long_shared_leads(self):
        graph = Graph(range(12), [(0, 2), (1, 2), (1, 8), (2, 3), (2, 4), (2, 5), (5, 6), (6, 7)])
        left, right = [0, 1], [7, 8, 9, 5]
        plans = list(breakpoints(graph, left, right, 2))
        for price in (Fraction(1, 10), Fraction(1), Fraction(5)):
            for rate in (Fraction(1, 3) / price, 1 / price):
                trial = credited_count(graph, left, right, 2, rate=rate)
                self.assertEqual(trial.count, 5)
                observed = 2 * trial.paired_rounds + price * trial.shared_steps
                budget = min(plan.cost - plan.shared + plan.shared / rate for plan in plans)
                self.assertLessEqual(observed, (2 + price * rate) * budget)

    def test_hidden_next_event_and_decision(self):
        for n in (1, 2, 4):
            row = verify(n)
            self.assertEqual(row["allocations"], (3 * n + 1) * (3 * n + 2) // 2)
            for placement in (None, (n, n, n), (n, 0, 2 * n), (n + 1, n, n - 1)):
                graph, s, t, anchor, _ = instance(n, placement)
                result = credited_count(graph, [s], [t], anchor)
                self.assertEqual(result.count, int(placement is not None))


if __name__ == "__main__":
    unittest.main()
