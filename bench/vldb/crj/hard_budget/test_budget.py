"""Independent finite checks. No heavy corpus, timings or worker state."""
from collections import Counter
from fractions import Fraction as F
from itertools import combinations, product
from math import comb
from random import Random
import unittest

from ..oracle.cut import Certificate
from ..oracle.graph import Graph
from ..oracle.replay import simulate
from .choose import Retention, choose
from .examples import cycle, incidence, linked, profiles
from .switches import moves


def cost(streams, lengths):
    paid = Counter()
    for root, n in lengths.items():
        paid.update(streams[root][:n])
    return paid.total(), len(paid)


def enumerate_all(streams, certificates):
    for vector in product(*(range(len(keys) + 1) for keys in streams.values())):
        lengths = dict(zip(streams, vector, strict=True))
        if all(c.decided(lengths["f", s], lengths["r", t]) for (s, t), c in certificates.items()):
            yield cost(streams, lengths)


class Budget(unittest.TestCase):
    def compare(self, streams, certificates, points):
        e, u = map(min, zip(*points, strict=True))
        for cap in (None, *range(max(0, u - 1), e + 2)):
            result = choose(streams, certificates, cap=cap)
            if cap is not None and cap < u:
                self.assertIsNone(result)
                continue
            plan = result.plan
            self.assertTrue(all(c.decided(plan.lengths["f", s], plan.lengths["r", t])
                                for (s, t), c in certificates.items()))
            self.assertEqual(cost(streams, plan.lengths), (plan.events, plan.cells))
            a, b, scalar = result.support
            self.assertEqual(min(a * y + b * x for x, y in points), scalar)
            self.assertEqual(a * plan.cells + b * plan.events, scalar)
            if cap is None and not e:
                self.assertIsNone(result.score)
                self.assertIsNone(result.lower)
                continue
            if cap is None:
                def objective(x, y):
                    return max(F(x, e), F(y, u))
                best = min(objective(x, y) for x, y in points)
                self.assertEqual(result.score, objective(plan.events, plan.cells))
                self.assertEqual(result.lower, F(scalar, a * u + b * e))
            else:
                best = min(x for x, y in points if y <= cap)
                self.assertLessEqual(plan.cells, cap)
                self.assertEqual(result.score, plan.events)
                self.assertEqual(result.lower, F(scalar - a * cap, b))
            self.assertLessEqual(result.lower, best)
            self.assertLessEqual(best, result.score)
            self.assertLessEqual(result.score, result.lower + result.additive)

    def test_all_two_vertex_graphs(self):
        rows = list(product((1, 2), repeat=2))
        for mask, inverse, plus in product(range(16), (False, True), (False, True)):
            graph = Graph((1, 2), [edge for i, edge in enumerate(rows) if mask >> i & 1])
            tapes, batch = profiles(graph, rows, inverse=inverse, plus=plus)
            for cert in (batch.one_sided, batch.meeting):
                self.compare(tapes, cert, set(enumerate_all(tapes, cert)))

    def test_abstract_tapes_with_shared_cells_and_staircases(self):
        rng = Random(6502)
        for _ in range(100):
            tapes = {(side, i): [(side, v, None) for v in rng.sample(range(4), 3)]
                     for side in "fr" for i in range(2)}
            cert = {(i, j): Certificate.witnesses(rng.randint(1, 3), rng.randint(1, 3),
                                                   [(1, 1)] if rng.random() < 0.35 else [])
                    for i, j in product(range(2), repeat=2)}
            points = set(enumerate_all(tapes, cert))
            self.compare(tapes, cert, points)
            for cap in (Retention(15, 1, 2), Retention(30, 2, 3)):
                bound = choose(tapes, cert, cap=cap)
                exact = min((x for x, y in points if cap.delivery * x + cap.cell * y <= cap.limit),
                            default=None)
                if exact is None:
                    self.assertIsNone(bound)
                else:
                    self.assertLessEqual(bound.lower, exact)
                    self.assertLessEqual(exact, bound.score)
                    self.assertLessEqual(bound.score, bound.lower + bound.additive)

    def test_offline_feasibility_does_not_imply_online_admission(self):
        for size in (1, 2, 16):
            length = 2 * size + 1
            goal = 3 * size + 3
            rows = [(1, goal)]
            traces = []
            for gap in (size + 1, 2 * size + 2):
                graph = Graph(range(1, goal + 1), [(i, i + 1) for i in range(1, goal) if i != gap])
                streams, batch = profiles(graph, rows)
                self.assertEqual(sorted(map(len, streams.values())), [length, 2 * length + 1])
                self.assertEqual(choose(streams, batch.meeting, cap=length).plan.events, length)
                trace = simulate(graph, rows, True, False, "meeting")
                self.assertEqual(len(trace["events"]), 2 * length)
                traces.append(trace["events"])
            self.assertEqual(traces[0][:-2], traces[1][:-2])
            self.assertNotEqual(traces[0][-2], traces[1][-2])
            self.assertNotEqual(traces[0][-1], traces[1][-1])

    def test_empty_free_and_bad_budgets(self):
        empty, no_demand = profiles(Graph((), []), [])
        self.compare(empty, no_demand.one_sided, {(0, 0)})
        tapes, batch = profiles(Graph((1,), []), [(1, 1)], plus=False)
        self.compare(tapes, batch.one_sided, {(0, 0)})
        for cap in (-1, 1.5, True):
            with self.assertRaises(ValueError):
                choose(tapes, batch.meeting, cap=cap)

    def test_both_gaps_and_uniform_ratio_can_be_tight(self):
        tapes, batch = cycle()
        self.assertFalse(any(batch.decisions.values()))
        forward = {r: len(tape) for r, tape in tapes.items() if r[0] == "f"}
        reverse = {r: len(tape) for r, tape in tapes.items() if r[0] == "r"}
        self.assertEqual(cost(tapes, forward), (32, 8))
        self.assertEqual(cost(tapes, reverse), (16, 16))
        self.assertEqual(len({frozenset(tapes[r]) for r in forward}), 1)
        for cert in (batch.one_sided, batch.meeting):
            # All 16 cross demands are negative. Omitting a root on both
            # sides always leaves their pair unresolved.
            self.compare(tapes, cert, {(32, 8), (16, 16)})
            result = choose(tapes, cert)
            self.assertEqual((result.lower, result.score), (F(3, 2), 2))
            self.assertEqual((result.additive, result.factor), (F(1, 2), F(4, 3)))
            result = choose(tapes, cert, cap=15)
            self.assertEqual((result.lower, result.score, result.additive), (18, 32, 14))
            blocked = {tapes["f", 1][0]}
            self.assertIsNone(choose(tapes, cert, cap=15, blocked=blocked))
            with self.assertRaisesRegex(ValueError, "no plan avoids"):
                choose(tapes, cert, blocked=blocked | {tapes["r", 5][0]})

    def test_private_delivery_and_shared_cell_retention(self):
        tapes, batch = cycle()
        certs = batch.meeting
        for d, c in ((1, 4), (3, 11), (1, 2), (4, 1)):
            for limit in range(0, 16 * (c + d) + 2):
                bound = choose(tapes, certs, cap=Retention(limit, d, c))
                feasible = [x for x, y in ((32, 8), (16, 16)) if d * x + c * y <= limit]
                if not feasible:
                    self.assertIsNone(bound)
                    continue
                self.assertEqual(bound.plan.events, min(feasible))
                self.assertLessEqual(d * bound.plan.events + c * bound.plan.cells, limit)
                self.assertLessEqual(bound.lower, bound.score)
                self.assertLessEqual(bound.score, bound.lower + bound.additive)
        bound = choose(tapes, certs, cap=Retention(79, 1, 4))
        self.assertEqual((bound.lower, bound.score, bound.additive), (17, 32, 15))
        for bad in ((1, -1, 1), (1, 1, 0), (2, True, 1)):
            with self.assertRaises(ValueError):
                Retention(*bad)
        with self.assertRaises(OverflowError):
            choose(tapes, certs, cap=Retention(0, 0, 1 << 63))

    def test_only_sinks_share(self):
        with self.assertRaises(ValueError):
            incidence(2, [(0, 1), (0, 1)], 2, 0)
        graph, rows = incidence(2, [(0, 1)], 1, 0)
        streams, batch = profiles(graph, rows)
        self.assertFalse(any(batch.decisions.values()))
        self.assertEqual(batch.one_sided, batch.meeting)
        for s in (1, 3):
            self.assertEqual(streams["f", s], [("f", s, None), ("f", s, 5), ("f", 5, None)])
        all_cells = Counter(cell for tape in streams.values() for cell in tape)
        self.assertEqual({k: v for k, v in all_cells.items() if v > 1}, {("f", 5, None): 2})
        self.assertEqual(cost(streams, {("f", 1): 3, ("f", 3): 3}), (6, 5))
        self.compare(streams, batch.meeting, set(enumerate_all(streams, batch.meeting)))

    def test_unsupported_optimum_on_real_tapes(self):
        for n in (6, 7, 8):
            links = list(combinations(range(n), 2))
            graph, rows = incidence(n, links, n - 1, 2)
            streams, batch = profiles(graph, rows)
            self.assertFalse(any(batch.decisions.values()))
            self.assertEqual(batch.one_sided, batch.meeting)
            # Every feasible plan dominates a plan with exactly one
            # exhaustion per disjoint pair. Check those plans explicitly.
            points = set()
            for sides in product("fr", repeat=n):
                roots = [(side, s if side == "f" else t)
                         for side, (s, t) in zip(sides, rows, strict=True)]
                point = cost(streams, {root: len(streams[root]) for root in roots})
                m = sides.count("f")
                events = n * (2 * n - 3) + 2 * m
                self.assertEqual(point, (events, events - comb(m, 2)))
                points.add(point)
            self.compare(streams, batch.meeting, points)
            e, u = map(min, zip(*points, strict=True))
            best = min(max(F(x, e), F(y, u)) for x, y in points)
            if n < 8:
                self.assertEqual(best, F(e, u))
        self.assertEqual((e, u, best), (104, 92, F(29, 26)))
        self.assertEqual(min(x for x, y in points if y <= 101), 116)
        answer = choose(streams, batch.one_sided, cap=101)
        self.assertEqual((answer.lower, answer.score, answer.components), (108, 120, 1))
        pure = choose(streams, batch.meeting)
        self.assertEqual((pure.lower, pure.score), (F(91, 85), F(26, 23)))
        self.assertEqual(pure.additive, F(6, 85))

    def test_connected_choices_split_in_the_required_order(self):
        for groups in (2, 9):
            streams, batch = linked(groups)
            cert = batch.meeting
            lengths = {r: len(tape) if r[0] == "r" else 0 for r, tape in streams.items()}
            final = {r: len(tape) if r[0] == "f" else 0 for r, tape in streams.items()}
            steps = list(moves(streams, cert, lengths, final, 4, 3))
            self.assertEqual(len(steps), groups)
            for i, step in enumerate(steps, 1):
                self.assertEqual((step.events, step.cells), (16, -12))
                for root, delta in step.increments:
                    lengths[root] += delta
                self.assertTrue(all(c.decided(lengths["f", s], lengths["r", t]) for (s, t), c in cert.items()))
                self.assertEqual(cost(streams, lengths), (104 * groups + 16 * i, 104 * groups - 12 * i))
                result = choose(streams, cert, cap=104 * groups - 12 * i)
                self.assertEqual(result.lower, result.score)
                self.assertEqual(result.score, 104 * groups + 16 * i)
            self.assertEqual(lengths, final)

    def test_diagonal_padding_parameters(self):
        # Check the reduction's integer arithmetic without allocating padding.
        for k, r in product((6, 17, 1000), (30, 32, 100)):
            n = k + r
            h = 100 * n * n
            q, p, total = h + k, r + 2, h + n
            for m in (0, comb(k, 2), comb(n, 2)):
                edges = comb(h, 2) + h * n + m
                gain = edges - p * total
                span = comb(q, 2) - gain
                self.assertEqual(span, 2 * h + p * n - m + comb(k, 2))
                self.assertGreater(span, 0)
                base = (p * q * gain + span - 1) // span
                self.assertGreater(base, total * (2 * total - 1 - p))
                threshold = F(base + p * q, base)
                self.assertEqual(int(threshold * (base - gain)), base + p * q - comb(q, 2))
                self.assertLess(p * q - comb(q, 2), 0)
