"""Check physical certificates independently of virtual purchase plans."""
from itertools import product
from random import Random
import unittest

from ..oracle.cut import Certificate
from ..oracle.graph import Graph, offline
from . import heights
from .materialize import _Failures, buffered
from .offline import calendar
from .schedule import limits
from .traversal import execute


class MaterializationChecks(unittest.TestCase):
    def test_seen_cells_only(self):
        failed = _Failures(False)
        failed.add(2, 0)
        failed.add(0, 2)
        self.assertFalse(failed.known(1, 1))
        self.assertTrue(Certificate.witnesses(3, 3, [(1, 1)]).decided(1, 1))
        self.assertTrue(failed.known(0, 2))
        rng = Random(575183)
        for _ in range(20):
            failed.clear()
            previous = []
            for _ in range(100):
                x, y = rng.randrange(61), rng.randrange(61)
                answer = any(x <= a and y <= b for a, b in previous)
                self.assertEqual(failed.known(x, y), answer)
                if not answer:
                    self.assertLessEqual(failed.add(x, y), 61)
                    previous.append((x, y))

    def test_actual_cursor_service_and_dynamic_oracle(self):
        rng = Random(14821)
        for _ in range(100):
            graph = Graph(range(4), [e for e in product(range(4), repeat=2) if rng.random() < .23])
            rows = [(rng.randrange(5), rng.randrange(5)) for _ in range(7)]
            plus, inverse = (bool(rng.randrange(2)) for _ in range(2))
            batch = offline(graph, rows, plus, inverse)
            truth = [batch.decisions[p] for p in rows]
            meeting = bool(rng.randrange(2))
            certs = batch.meeting if meeting else batch.one_sided
            arguments = dict(plus=plus, inverse=inverse, meeting=meeting)
            cap = rng.randrange(2, 8)
            opt = calendar(rows, certs, cap)

            def test(s, t, x, y):
                if certs[s, t].decided(x, y):
                    return batch.decisions[s, t]
                return None

            for policy in ("flush", "cut", "near", "alternate", "hybrid"):
                baseline = execute(graph, rows, cap, policy, **arguments)
                for mode in ("defer", "retain", "bypass"):
                    observed = execute(graph, rows, cap, policy, mode=mode, **arguments)
                    expected = buffered(rows, cap, policy, test, lambda *_: None,
                                        mode=mode, independent=not meeting)
                    self.assertEqual(observed, expected)
                    answers, virtual, physical = observed
                    if mode != "bypass":
                        self.assertEqual((answers, virtual), baseline)
                        self.assertEqual(physical.wider_answers, 0)
                    if virtual.refused:
                        self.assertIsNone(answers)
                        if policy != "flush":
                            self.assertIsNone(opt)
                    else:
                        self.assertEqual(answers, truth)
                        self.assertGreaterEqual(physical.events, opt)
                        if policy != "flush":
                            self.assertLessEqual(virtual.events, limits(cap, policy)[1] * opt)
                    self.assertLessEqual(physical.frontier, cap + 1)

    def test_height_repairs_drive_reversible_cursors(self):
        rows = [(s, t) for s in range(3) for t in range(3)] * 2
        for mask in range(16):
            edges = [(i // 2, i % 2) for i in range(4) if mask & (1 << i)]
            graph = Graph(range(3), edges)
            batch = offline(graph, rows, True, False)
            for meeting in (False, True):
                opts = dict(scheduler=heights.serve, meeting=meeting)
                answer, eager = execute(graph, rows, 8, 7, **opts)
                self.assertEqual(answer, [batch.decisions[p] for p in rows])
                for mode in ("defer", "retain", "bypass"):
                    real, virtual, traffic = execute(graph, rows, 8, 7, mode=mode, **opts)
                    self.assertEqual(real, answer)
                    self.assertLessEqual(traffic.events, virtual.events)
                    self.assertLessEqual(traffic.peak, 8)
                    if mode != "bypass":
                        self.assertEqual(virtual, eager)

    def test_wider_physical_checks_can_regress(self):
        graph = Graph(range(4), [(0, 2), (0, 3), (1, 0), (1, 1), (2, 0), (2, 1)])
        rows = [(1, 3), (0, 0)]
        for mode, work in (("defer", 24), ("retain", 19), ("bypass", 20)):
            answers, _, traffic = execute(graph, rows, 5, "near", mode=mode, meeting=False)
            self.assertEqual(answers, [True, True])
            self.assertEqual(traffic.events, work)

    def test_retained_first_event_is_invisible_at_virtual_length_zero(self):
        graph = Graph(range(4), [(1, 3), (2, 1)])
        rows = [(1, 2), (1, 3)]
        answers, stats, traffic = execute(graph, rows, 2, "cut", mode="retain")
        self.assertEqual((answers, stats), execute(graph, rows, 2, "cut"))
        self.assertEqual(stats.events, 4)
        self.assertEqual(traffic.events, 2)

    def test_tighter_than_eager_bound_and_public_signs(self):
        graph = Graph(range(3), [])
        rows = [(0, 1), (2, 1)]
        answers, stats, traffic = execute(graph, rows, 4, "flush", mode="defer")
        self.assertEqual(answers, [False, False])
        self.assertEqual(stats.events, 2)
        self.assertEqual(traffic.events, 2)
        self.assertEqual(traffic.backtracks, 0)
        answers, stats, traffic = execute(graph, rows[:1], 4, "flush", mode="defer")
        self.assertEqual(answers, [False])
        self.assertEqual((stats.events, traffic.events), (2, 1))
