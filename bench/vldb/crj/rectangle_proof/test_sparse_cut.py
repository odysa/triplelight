"""Adversarial implicit min-cut probes, including direction and arithmetic guards."""
import unittest
from itertools import product
from random import Random

from .sparse_checks import compare, fixture
from .sparse_cut import _Axis, _caps, _hard, solve
from .walks import Snapshot


def _lower(graph, left, right, plus):
    # Enumerate small matchings independently of the rectangle formula.
    reachable = graph.closure(left, plus, False)
    active = [(s, t) for s, t in product(left, right) if plus or s != t]
    positive = [(s, t) for s, t in active if t in reachable[s]]
    a = {s for s, t in positive if graph.first(1, t) != s}
    b = {t for s, t in positive if graph.first(0, s) != t}
    remainder = [(s, t) for s, t in active if s not in a and t not in b]

    def largest(edges):
        return max((1 + largest([(x, y) for x, y in edges[i + 1:] if x != s and y != t])
                    for i, (s, t) in enumerate(edges)), default=0)

    return len(a) + len(b) + largest(remainder)


class SparseCut(unittest.TestCase):
    def test_sensitivity_after_deleting_each_role(self):
        rng = Random(562)
        for _ in range(32):
            graph = Snapshot(range(5), (e for e in product(range(5), repeat=2) if rng.random() < .2))
            a, b = dict.fromkeys(range(3)), dict.fromkeys(range(1, 4))
            for plus in (False, True):
                left, right = _Axis(graph, a, b, plus, False), _Axis(graph, b, a, plus, True)
                pairs = _hard(left, right, plus, "meeting")
                lower, upper = _caps(left, right, pairs, plus, "meeting", True)
                self.assertEqual(lower, _lower(graph, a, b, plus))
                for s, cap in left.caps.items():
                    self.assertEqual(upper - cap, _lower(graph, a.keys() - {s}, b, plus))
                for t, cap in right.caps.items():
                    self.assertEqual(upper - cap, _lower(graph, a, b.keys() - {t}, plus))

    def test_empty_omissions_and_diagonal(self):
        graph = Snapshot(range(10), [(0, 8), (1, 9)])
        report, _, trimmed, _ = compare(graph, (0, 1), tuple(range(8)), False, False, "meeting")
        self.assertEqual((report.optimum, report.count), (6, 8))
        self.assertGreater(report.events_read, report.baseline)
        self.assertEqual(trimmed.optimum, report.optimum)
        for known in (True, False):
            graph = Snapshot([0], [], known=known)
            trial, *_ = compare(graph, (0, 1), (0, 1), False, False, "meeting")
            self.assertEqual((trial.optimum, trial.count), (2 if known else 0, 2))
            singleton, *_ = compare(graph, (1,), (1,), False, False, "meeting")
            self.assertEqual((singleton.roles, singleton.count), (0, 0))
            empty, _ = solve(graph, [], [(0, 7)], method="delete")
            self.assertEqual((empty.events_read, empty.count), (0, 0))

    def test_interior_meeting_and_inverse(self):
        graph = Snapshot(range(3), [(0, 1), (1, 2)])
        for model, expected in [("direct", 3), ("first", 3), ("meeting", 2)]:
            a, *_ = compare(graph, (0,), (1, 2), True, False, model)
            b, *_ = compare(graph, (1, 2), (0,), True, True, model)
            self.assertEqual((a.optimum, b.optimum), (expected, expected))

    def test_subtract_negative_mass_before_narrowing(self):
        arcs = [(0, 2), (2, 3), (4, 5)]
        a, b = [(0, 2)], [(3, 7), (5, (1 << 64) - 1)]
        for method in ("axis", "packing", "delete"):
            result, _ = solve(Snapshot(range(6), arcs), a, b, method=method)
            self.assertEqual(result.count, 14)
            with self.assertRaises(OverflowError):
                solve(Snapshot(range(6), arcs + [(2, 5)]), a, b, method=method)

    def test_clipped_horizons_and_network_regression(self):
        graph, left, right = fixture(8, "detour")
        rows, columns = tuple(dict(left)), tuple(dict(right))
        axis, packed, trimmed, unit = compare(graph, rows, columns, True, False, "meeting")
        self.assertLess(trimmed.events_read, packed.events_read)
        self.assertLess(packed.events_read, axis.events_read)
        self.assertLess(trimmed.arcs, unit.arcs)
        # Grid case 1892. Fewer reads can still require more implication arcs.
        mask = 1892 // 30
        graph = Snapshot(range(3), [divmod(i, 3) for i in range(9) if mask >> i & 1])
        axis, _, trimmed, _ = compare(graph, (0, 1, 2), (0, 1, 2), True, False, "meeting")
        self.assertEqual((axis.events_read, trimmed.events_read), (16, 12))
        self.assertEqual((axis.arcs, trimmed.arcs), (19, 23))

    def test_release_shapes(self):
        for n, k, steps, positive, exact in [(127, 127, 0, range(126), 254),
                                            (7, 1, 0, [3], 5),
                                            (102, 1, 103, range(101), 205)]:
            left = [(v, 1) for v in range(1, n + 1)]
            right = [(v, 1) for v in range(n + 1, n + k + 1)]
            edges = [(v + 1, 0) for v in positive] + [(0, v) for v, _ in right]
            chain = [n] + list(range(n + k + 1, n + k + steps + 1))
            edges.extend(zip(chain, chain[1:]))
            graph = Snapshot(range(n + k + steps + 1), edges)
            result, _ = solve(graph, left, right, method="delete")
            self.assertEqual((result.optimum, result.count), (exact, k * len(positive)))
