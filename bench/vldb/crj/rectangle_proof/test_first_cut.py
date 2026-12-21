"""Reject incomplete contact assumptions and cross-check compressed obligations."""
from copy import deepcopy
from itertools import product
from random import Random
import unittest

from .contact_checks import compare
from .first_cut import optimum
from .probe_traces import check
from .producer import evaluate
from .reserve import evaluate as online
from .walks import Snapshot


class FirstContactChecks(unittest.TestCase):
    def test_three_distinct_hole_colors_are_needed(self):
        graph = Snapshot(range(3), [(0, 1), (1, 2), (2, 0)])
        factor = (0, 1, 2)
        self.assertIsNone(compare(graph, factor, factor, False, "direct"))
        self.assertIsNone(compare(graph, factor, factor, False, "first"))
        result = compare(graph, factor, factor, False, "meeting")
        self.assertEqual(result.optimum, 6)
        self.assertEqual(result.count, 54)

    def test_full_negative_exhaustion_and_isolated_identities(self):
        graph = Snapshot(range(12), [(0, 11)])
        result = compare(graph, (0,), tuple(range(1, 11)), True, "direct", vectors=False)
        self.assertEqual(result.optimum, 3)
        self.assertEqual(result.lower, 1)
        graph = Snapshot([0, 1, 2], [], known=False)
        result = compare(graph, (0, 3), (0, 3), False, "meeting")
        self.assertEqual((result.optimum, result.count, result.roles), (0, 2, 0))

    def test_one_loop_can_be_the_only_affordable_extra(self):
        graph = Snapshot(range(8), [(0, 0)])
        result = compare(graph, (0,), (1, 2, 3), True, "first")
        self.assertEqual((result.optimum, result.events_read), (2, 5))

    def test_implicit_random_demand_and_closure_orders(self):
        rng = Random(341093)
        for _ in range(500):
            p = rng.choice((.02, .08, .2, .55))
            graph = Snapshot(range(6), [e for e in product(range(6), repeat=2) if rng.random() < p])
            left, right = [tuple(sorted(rng.sample(range(7), rng.randrange(1, 8)))) for _ in range(2)]
            model = rng.choice(("direct", "first", "meeting"))
            result = compare(graph, left, right, rng.choice((False, True)), model,
                             inverse=rng.choice((False, True)), vectors=False)
            if result is not None:
                self.assertLessEqual(result.events_read, 3 * result.roles)

    def test_mass_above_word_limit_only_rejected_on_a_real_contribution(self):
        graph = Snapshot([0, 1, 2], [(0, 2)])
        mass = (1 << 64) - 1
        with self.assertRaises(OverflowError):
            optimum(graph, [(0, 2)], [(2, mass)])
        result = optimum(graph, [(0, mass)], [(1, mass)])
        self.assertEqual(result.count, 0)

    def test_sampled_anchor_can_cost_more_on_fallback(self):
        graph = Snapshot(range(4), [(0, 2), (1, 1), (2, 0), (3, 0), (3, 1), (3, 3)])
        left = [(i, 1) for i in range(4)]
        right = [(i, 1) for i in (0, 2, 3)]
        cfg = dict(plus=False, model="direct")
        self.assertIsNone(compare(graph, tuple(range(4)), (0, 2, 3), **cfg))
        old = online(graph, left, right, policy="reserve", **cfg)
        new = online(graph, left, right, policy="contact", **cfg)
        self.assertEqual((old.events, new.events), (16, 18))
        self.assertEqual((old.count, new.count), (7, 7))
        self.assertFalse(new.certified)

    def test_unopened_direct_reverse_identity_coverage(self):
        graph = Snapshot(range(5), [(1, 0), (1, 1)])
        result = online(graph, [(0, 2), (1, 5)], [(0, 3)], plus=True, policy="contact")
        self.assertEqual((result.count, result.explicit, result.events), (15, 0, 2))
        self.assertTrue(result.certified)

    def test_online_failure_keeps_no_partial_count(self):
        graph = Snapshot(range(3), [(0, 1), (1, 2)])
        cfg = dict(policy="contact", model="first")
        for budget in (0, 1):
            run = online(graph, [(0, 1)], [(2, 1)], budget=budget, **cfg)
            self.assertEqual((run.failure, run.count), ("budget", None))
        run = online(graph, [(0, 2)], [(2, 2**63)], **cfg)
        self.assertEqual((run.failure, run.count), ("overflow", None))

    def test_sparse_positive_probe_and_outstanding_reservation(self):
        for reverse in (False, True):
            arcs = [(0, 3), (1, 3), (3, 2)]
            rows = [[0, 2], [1, 2]]
            if reverse:
                arcs = [(t, s) for s, t in arcs]
                rows = [row[::-1] for row in rows]
            graph = Snapshot(range(4), arcs)
            strategy = "reserve-reverse" if reverse else "reserve"
            side, peer = ("r", "f") if reverse else ("f", "r")
            events = [[1, *rows[0], side, 0, 1, 3, False],
                      [1, *rows[0], peer, 2, 1, 3, False],
                      [2, *rows[1], side, 1, 1, 3, False]]
            batch = dict(pairs=rows, plus=True, inverse=False)
            trace = dict(**batch, v=1, strategy=strategy, predicate_known=True, events=events,
                         decisions=[[2, *p, "meet", True] for p in rows], zero=[])
            log = dict(strategy=strategy, rounds=2, events=3, matched_pairs=1,
                       extra_probes=1, reserved=1, redeemed=0)
            result = check(graph, batch, trace, strategy, log)
            self.assertEqual((result["packing"], result["optimum"]), (2, 3))
            altered = deepcopy(trace)
            altered["events"].reverse()
            with self.assertRaises(ValueError):
                check(graph, batch, altered, strategy, log)

    def test_native_style_expansion_checks_multiplicity_and_correlation(self):
        fixture = dict(dictionary={str(i): str(i) for i in range(1, 8)},
                       triples=[[1, 2, 3], [1, 2, 4], [5, 2, 6], [1, 7, 5]], edge=7,
                       source=dict(root="s", patterns=[["?s", 2, "?u"]], entries=[[1, 2], [5, 1]], mass=3),
                       target=dict(root="t", patterns=[["?t", 2, 6]], entries=[[5, 1]], mass=1))
        result = evaluate(fixture)
        self.assertEqual([r["count"] for r in result["tests"]], [2, 3, 0, 1])
        broken = deepcopy(fixture)
        broken["source"]["mass"] = 2
        with self.assertRaisesRegex(ValueError, "explicit BGP"):
            evaluate(broken)
        broken = deepcopy(fixture)
        broken["target"]["root"] = "u"
        broken["target"]["patterns"][0][0] = "?u"
        with self.assertRaisesRegex(ValueError, "cross-axis"):
            evaluate(broken)
