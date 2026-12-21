"""Small global assignment checks, an actual wildcard tie and physical counterexamples."""

from collections import Counter
from itertools import product
from random import Random
import unittest

from route_cut import Design, Placement, solve
from route_exhaust import audit, dilemma, instances
from route_layout import Layout, Prices, Probe
from route_requests import MAX_CALL, anchors, separate, validate
from route_verify import charge


def collect(design, probes, prices):
    hard, clauses, price = set(), set(), 0
    for p, n in probes:
        record = solve(design, p, prices)
        price += n * record.price
        hard.update(record.implications)
        clauses.update(record.conditional)
    placement = design.place(hard, clauses, indexed=True)[0]
    for p, _ in probes:
        charge(design, p, solve(design, p, prices, placement), prices, placement)
    return price, placement.savings


class RouteTests(unittest.TestCase):
    def test_all_small_assignments(self):
        result = audit()
        self.assertEqual(result["instances"], 161)
        self.assertEqual((result["probes"], result["legal"], result["preserving"]), (317, 10657, 3302))
        self.assertEqual((result["conditional"], result["searches"]), (23, 1288))
        self.assertGreater(result["cuts"], result["searches"])

    def test_optional_bypass_requires_a_real_split(self):
        design, probes, prices = dilemma()
        base, choice = (solve(design, p, prices) for p in probes)
        self.assertEqual((base.price, choice.price), (154, 180))
        # The expansion retains one redundant clause for the mandatory first donor.
        self.assertEqual(choice.implications, {(0, design.omit[1, 0])})
        self.assertEqual(choice.conditional, {(0, design.omit[1, j], design.maps[0, 0]) for j in (0, 1)})
        edges = base.implications | choice.implications
        winner, trail = design.place(edges, choice.conditional)
        self.assertEqual((winner.savings, len(trail)), (42, 3))
        self.assertEqual(winner.omitted, {(1, 1)})
        self.assertEqual(winner.mappings, {(0, 0), (1, 1)})
        self.assertFalse(solve(design, probes[1], prices, winner).wildcard)
        with self.assertRaises(ValueError):
            design.place(edges, choice.conditional, limit=1)
        # Billing two separate side directories reverses this selection.
        small, _ = design.place(edges, choice.conditional, indexed=True)
        self.assertEqual(small, Placement(frozenset(), frozenset(), 0))
        self.assertTrue(solve(design, probes[1], prices, small).wildcard)

    def test_weight_independence_and_ties(self):
        design, jobs, prices = dilemma()
        outcomes = set()
        for a, b in ((1, 300), (1, 1), (5000, 1)):
            price, saving = collect(design, [(jobs[0], a), (jobs[1], b)], prices)
            self.assertEqual(price, a * 154 + b * 180)
            outcomes.add(saving)
        self.assertEqual(outcomes, {0})

    def test_rank_caps_and_gaps(self):
        for limit, expected in ((200, 194), (100, 228)):
            layout = Layout(((50, 30, 50), (40,)), ({}, {}), limit=limit)
            design = Design(layout)
            record = solve(design, Probe((0, 2)), Prices(64, 0))
            self.assertEqual(record.price, expected)
            self.assertEqual((0, 1) in record.native, limit == 200)

    def test_directory_charge_boundaries(self):
        data = Layout(((64,) * 257, (64,) * 256), ({0: (2,), 1: (3,)}, {0: (2,)}))
        design = Design(data)
        for marks, cost in (((), 0), (((0, 0),), 80), (((0, 0), (0, 1)), 80), (((0, 1), (1, 0)), 120)):
            self.assertEqual(design.directory(marks), cost)

    def test_joint_requests_equal_their_factored_image(self):
        rng = Random(21432)
        for sample, _, prices in instances(90):
            layout = sample.layout
            design = Design(layout)
            n = len(layout.lengths[0])
            cases = Counter()
            for _ in range(8):
                a, c = rng.randrange(n), rng.randrange(n)
                b, d = rng.randrange(a + 1, n + 1), rng.randrange(c + 1, n + 1)
                for x, y in product(range(n), range(1, n + 1)):
                    if x >= y or any(not set(layout.offers[0][i]) & set(range(x, y))
                                     for i in range(a, b) if i in layout.offers[0]):
                        continue
                    cases[a, b, c, d, x, y] += 1
            raw = [[*key, count] for key, count in cases.items()]
            rows = list(separate(layout, raw, both="union", call=MAX_CALL))
            validate(layout, {"ranges": rows, "anchors": cases.total()})
            for wild in (False, True):
                coupled = [(Probe(tuple(range(a, b)), tuple(range(c, d)), tuple(range(x, y)) if wild else ()), n)
                           for a, b, c, d, x, y, n in raw]
                reduced = list(anchors(layout, rows, wildcard=wild, call=prices.call))
                self.assertEqual(collect(design, coupled, prices), collect(design, reduced, prices))

    def test_fail_closed(self):
        design, _, prices = dilemma()
        for probe in (Probe((1, 0)), Probe((0, 0)), Probe((2,)), Probe((), (0,), (1,)), Probe((0,), (), (1,))):
            with self.assertRaises(ValueError):
                solve(design, probe, prices)
        with self.assertRaises(ValueError):
            Layout(((100,), (100,)), ({0: (1,)}, {}))
        with self.assertRaises(ValueError):
            validate(design.layout, {"ranges": [[0, 1, 1, 2, 0, 2, 1]], "anchors": 0})
