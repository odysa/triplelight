"""Controls for real profile inputs, graph information and optional hub pruning."""
from fractions import Fraction as F
from graphlib import TopologicalSorter
import unittest

from . import hints, hub, probes
from .exact import reveal
from .family import Family
from .pool import gate, solve
from .rotations import Schedule, lottery


def weak_component(data, root):
    queue, seen = [root], {root}
    for v in queue:
        for adj in data.graph.orient(False):
            for x in adj.get(v, ()):
                if x not in seen:
                    queue.append(x)
                    seen.add(x)
    return seen


class Layout(unittest.TestCase):
    def test_raw_profile_and_component_leak(self):
        f = Family(2, 1, 7)
        worlds = [probes.instance(f, i) for i in (None, 0, 1)]
        sizes = [tuple(len(weak_component(w, v)) for v in w.rows[0]) for w in worlds]
        self.assertEqual(sizes, [(10, 15), (16, 4), (16, 4)])
        for reverse in (False, True):
            rows = [hints.blocks(w, reverse) for w in worlds]
            self.assertEqual([list(map(len, table)) for table in rows], [[34]] * 3)
            profiles = [hints.profile_inputs(block, adaptive=False) for block, in rows]
            self.assertEqual(profiles[0], profiles[1])
            if not reverse:
                self.assertEqual([table[0][-1] for table in rows], [(38, 39), (38, 39), (38, 21)])
                bounds = [hints.point_bounds(table, (38, 39)) for table in rows]
                self.assertEqual(bounds, [(1, 1), (1, 1), (0, 0)])
                # The metadata selects a strategy, never an unchecked verdict.
                for i, (view, data) in enumerate(zip(bounds, worlds, strict=True)):
                    candidate = 0 if view == (1, 1) else 1
                    plan = Schedule(0, (candidate,), (1 - candidate,))
                    paid = probes.run(f, data, 1, plan)
                    self.assertTrue(paid.complete)
                    costs = (f.short, f.short) if i else (f.n * f.forward, f.cells)
                    self.assertEqual((paid.events, paid.cells), costs)
        self.assertEqual(solve(f, 0).randomized, F(11, 9))
        self.assertEqual(solve(f, 1).randomized, F(194, 185))
        a, z = F(gate(f, 1), f.cells), F(f.gate, f.short)
        self.assertEqual(1 + a * z / (a + z), F(187, 178))

    def _check_blocks(self, worlds, reverse):
        first = hints.blocks(worlds[0], reverse)
        altered = set()
        for alternative in worlds[1:]:
            dirty = set()
            current = hints.blocks(alternative, reverse)
            for k, (x, y) in enumerate(zip(first, current, strict=True)):
                if x == y:
                    continue
                dirty.add(k)
                self.assertEqual(len(x), hints.BLOCK)
                self.assertEqual([j for j, pair in enumerate(zip(x, y, strict=True)) if pair[0] != pair[1]],
                                 [64, 66])
                for adaptive in (False, True):
                    self.assertEqual(hints.profile_inputs(x, adaptive=adaptive),
                                     hints.profile_inputs(y, adaptive=adaptive))
            self.assertEqual(len(dirty), 2)
            self.assertTrue(altered.isdisjoint(dirty))
            altered.update(dirty)

    def test_padded_profiles_and_words(self):
        for f, b in ((Family(2, 1, 7), 1), (Family(3, 2, 19), 1), (Family(5, 7, 85), 2)):
            worlds, ids = hints.padded(f)
            for reverse in (False, True):
                self._check_blocks(worlds, reverse)
            union = TopologicalSorter()
            # Ask for one public ordering that also puts sources before the goal.
            for s, t in worlds[0].rows:
                union.add(t, s)
            solution = solve(f, b)
            for fault, data in zip((None, *range(f.n)), worlds, strict=True):
                self.assertEqual(weak_component(data, data.rows[0][0]), data.graph.nodes)
                for u, v in hints.edges(data):
                    union.add(v, u)
                original = probes.instance(f, fault)
                before = reveal(original.graph, original.rows)
                after = reveal(data.graph, data.rows)
                self.assertEqual((before.events, before.cells), (after.events, after.cells))
                expected = tuple(tuple(ids[x] if x is not None else None for x in word) for word in before.words)
                self.assertEqual(expected, after.words)
                for _, action in lottery(f, solution):
                    self.assertEqual(probes.run(f, original, b, action), probes.run(f, data, b, action))
            self.assertEqual(set(union.static_order()), worlds[0].graph.nodes)


class Reuse(unittest.TestCase):
    def test_all_reverse_thresholds_and_every_fault(self):
        for f, b in ((Family(2, 1, 7), 0), (Family(2, 1, 7), 1), (Family(3, 2, 19), 1),
                     (Family(5, 7, 85), 2), (Family(3, 1, 11), 3)):
            worlds, _ = hints.padded(f)
            solution = hub.bounds(f, b)
            candidates = []
            for r in range(f.n - b + 1):
                action = Schedule(r, tuple(range(f.n - b, f.n)), tuple(range(r, f.n - b)))
                terms = []
                for i, data in enumerate(worlds, -1):
                    cost = hub.run(f, data, b, action)
                    if i < 0:
                        self.assertEqual(cost, f.cells + gate(f, r))
                        terms.append(F(cost, f.cells))
                    else:
                        extra = f.common + 6 * (i - r + 1) if i in action.order else 0
                        self.assertEqual(cost, f.short + extra)
                        terms.append(F(cost, f.short))
                candidates.append(max(terms))
            self.assertEqual(min(candidates), solution.deterministic)
            for i, data in enumerate(worlds):
                expectation = sum(w * hub.run(f, data, b, a) for w, a in hub.mixture(f, b))
                self.assertEqual(expectation / (f.short if i else f.cells), solution.mixture)

    def test_two_actions_can_lose(self):
        f = Family(2, 1, 7)
        b = hub.bounds(f, 0)
        self.assertFalse(b.certified)
        self.assertEqual(b.mixture, F(323, 263))
        # Both gate orders and both nonzero reverse depths.
        actions = [Schedule(0, (), (0, 1)), Schedule(0, (), (1, 0)),
                   Schedule(1, (), (1,)), Schedule(2, (), ())]
        prior = [F(k, 1016) for k in (855, 21, 140)]
        strategy = [F(k, 1016) for k in (0, 105, 70, 841)]
        value = F(1241, 1016)
        self.assertLess(value, b.mixture)
        matrix = []
        for i in (None, 0, 1):
            data = probes.instance(f, i)
            opt = f.cells if i is None else f.short
            row = [F(hub.run(f, data, 0, action), opt) for action in actions]
            matrix.append(row)
            self.assertEqual(sum(p * x for p, x in zip(strategy, row, strict=True)), value)
        for column in zip(*matrix, strict=True):
            self.assertGreaterEqual(sum(p * x for p, x in zip(prior, column, strict=True)), value)

    def test_reported_prices(self):
        for f, b, private, shared in (
            (Family(2, 1, 7), 1, F(194, 185), F(194, 185)),
            (Family(3, 2, 19), 1, F(709, 566), F(1917, 1553)),
            (Family(5, 7, 85), 2, F(3217, 2587), F(2827, 2422)),
        ):
            self.assertEqual(solve(f, b).randomized, private)
            result = hub.bounds(f, b)
            self.assertTrue(result.certified)
            self.assertEqual(result.mixture, shared)

    def test_scaling_arithmetic_only(self):
        f, b = Family(100, 10**6, 1_800_001), 19
        result = hub.bounds(f, b)
        self.assertTrue(result.certified)
        self.assertLess(F(1449, 1000), result.mixture)
        self.assertLess(result.mixture, F(145, 100))
        self.assertGreater(solve(f, b).randomized, F(187, 100))

    def test_refuse_incomplete_or_positive_hub(self):
        with self.assertRaises(ArithmeticError):
            hub._closed(1, 3, {(1, None): 2, (1, 2): None})
        with self.assertRaises(ArithmeticError):
            hub._closed(1, 2, {(1, None): 2, (1, 2): None})
        with self.assertRaises(ArithmeticError):
            hub._closed(1, 3, {(1, None): 2, (1, 2): 2})
