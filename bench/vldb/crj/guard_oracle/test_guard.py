"""Brute-force shortest proof, subset scheduling and trace corruption checks."""
from collections import deque
from copy import deepcopy
from itertools import product
import json
from math import inf
from pathlib import Path
import unittest

from .__main__ import inputs, report, trace
from .comparator import compare, key, replay
from .offline import distance, optimum, shortest


def search(lists):
    """Breadth-first enumeration including every legal sub-maximal target."""
    todo = deque([(0, 0)])
    seen = {0}
    while todo:
        floor, cost = todo.popleft()
        for values in lists:
            for target in range(floor + 1):
                successor = min((k for k in values if k >= target), default=None)
                if successor is None:
                    return cost + 1
                if successor not in seen:
                    seen.add(successor)
                    todo.append((successor, cost + 1))
    return inf


class Oracle(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.truths, cls.signature = inputs()

    def test_local_greedy_matches_all_shortest_sequences(self):
        sets = [{x for x in range(1, 4) if m >> (x-1) & 1} for m in range(8)]
        for arity in (1, 2, 3, 4):
            for lists in product(sets, repeat=arity):
                self.assertEqual(shortest(lists), search(lists))

    def test_group_knapsack_matches_subset_enumeration(self):
        for truth in self.truths:
            best, _ = optimum(truth, 16)
            weights, costs = {}, {}
            for frame in truth.frames:
                k = key(truth.case, frame)
                weights[k] = weights.get(k, 0) + 1
                costs[k] = distance(truth.case.atoms, frame)
            alternatives = []
            for bits in product((False, True), repeat=len(costs)):
                take = [k for k, yes in zip(costs, bits, strict=True) if yes]
                alternatives.append((sum(costs[k] for k in take), sum(weights[k] for k in take)))
            for b in (0, 1, 4, 8, 16):
                self.assertEqual(best[b], max(n for cost, n in alternatives if cost <= b))

    def test_replay_rejects_fabricated_empty_ranges(self):
        atoms = (("x", 10, "z"),)
        for step in (["seek", 0, 0, 1, 1], ["seek", 0, 0, 0, None],
                     ["count", 0, 0], ["count", 0, True]):
            with self.assertRaises(ValueError):
                replay(atoms, {}, {(1, 10, 2)}, [step])

    def test_reuse_must_preserve_bindings_and_scope_and_cap(self):
        truth = next(t for t in self.truths if t.case.key == "live-4-graph_var-1-1")
        original = trace([truth], self.signature, "shared", 32)
        self.assertGreater(compare([truth], self.signature, original)["reuse"], 0)
        for frame in (1, 2):
            # Frame 1 changes graph. Frame 2 changes initial bindings.
            bad = deepcopy(original)
            bad["requests"][0]["frames"][frame] = dict(reuse=0)
            with self.assertRaises(ValueError):
                compare([truth], self.signature, bad)
        bad = dict(original, budget=0)
        with self.assertRaises(ValueError):
            compare([truth], self.signature, bad)
        bad = deepcopy(original)
        bad["requests"][0]["bag_sha256"] = "0" * 64
        with self.assertRaises(ValueError):
            compare([truth], self.signature, bad)

    def test_reproduces_all_cases_and_negative_controls(self):
        expected = Path(__file__).resolve().parents[3] / "results/crj-guard-oracle/synthetic.json"
        summary = report(self.truths, self.signature)
        self.assertTrue(all(n > 0 for n in summary["unsafe_cases"].values()))
        self.assertEqual(json.dumps(summary, sort_keys=True, indent=2) + "\n", expected.read_text())
