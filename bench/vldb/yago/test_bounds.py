"""Compare compressed work, directional certificates and archived event counts to explicit checks."""
from itertools import product
import json
from pathlib import Path
import unittest

from yago_margin import DEPTHS, lower_price, margins
from yago_oracle import count
from yago_profile import WalkGraph, independent, replay
from oracle.graph import Cursor

ARTIFACT = Path(__file__).resolve().parents[2] / "results/system-yago-v1"
NODES = range(3)
ARCS = list(product(NODES, repeat=2))


def relations():
    for mask in range(1 << len(ARCS)):
        yield [(a, b) for bit, (a, b) in enumerate(ARCS) if mask & (1 << bit)]


def race(graph, s, t):
    a = Cursor(s, graph.forward)
    b = Cursor(t, graph.reverse)
    while not (a.done or b.done):
        a.step()
        b.step()
        if t in a.arrived or s in b.arrived:
            return True, a.length + b.length
    return False, a.length + b.length


class Costs(unittest.TestCase):
    def test_all_three_node_relations_with_cycles_and_unequal_weights(self):
        left, right = {0: 2, 1: 1}, {0: 3, 1: 2, 2: 1}
        for arcs in relations():
            graph = WalkGraph(NODES, arcs)
            result = independent(graph, left, right)
            distinct = repeated = count_rows = positives = 0
            for s, t in product(left, right):
                hit, cost = race(graph, s, t)
                distinct += cost
                repeated += cost * left[s] * right[t]
                positives += hit
                count_rows += hit * left[s] * right[t]
            self.assertEqual(result["positive_pairs"], positives)
            self.assertEqual(result["answer"], count_rows)
            self.assertEqual(result["independent_per_pair"], distinct)
            self.assertEqual(result["independent_per_witness"], repeated)
            for s in NODES:
                prices = [lower_price(graph.forward, s, d) for d in DEPTHS]
                self.assertEqual(prices, sorted(prices))
                self.assertEqual(prices[-1], prices[-2])

    def test_absent_seed_and_transpose(self):
        graph = WalkGraph([0, 1], [(0, 1)])
        original = replay(graph, {0: 1, 2: 3}, {1: 2})
        other = replay(WalkGraph([0, 1], [(1, 0)]), {1: 2}, {0: 1, 2: 3})
        self.assertEqual(original["forward"], other["reverse"])
        self.assertEqual(original["optimum"], other["optimum"])
        self.assertEqual(original["answer"], 2)

    def test_margin_even_if_every_positive_is_free(self):
        # For every nonempty set I of unfinished rows the cheapest negative-only
        # completion exhausts exactly those columns with a negative in I.
        weights = [{0: 1, 1: 1, 2: 1}, {0: 1, 1: 3, 2: 5}]
        for arcs in relations():
            possible = {s: {t for u, t in arcs if u == s} for s in NODES}
            for f, r in product(weights, repeat=2):
                bounds = dict(margins(f, r, possible))
                for mask in range(1, 8):
                    unfinished = {i for i in NODES if mask & (1 << i)}
                    need = set(NODES) - set.intersection(*(possible[s] for s in unfinished))
                    difference = sum(r[t] for t in need) - sum(f[s] for s in unfinished)
                    self.assertLessEqual(max(bounds[s] for s in unfinished), difference)

    def test_inconclusive_margin_can_still_have_optimal_direction(self):
        # A staircase has an inconclusive row despite its negative perfect matching.
        f = r = {0: 1, 1: 1, 2: 1}
        possible = {0: {0, 1}, 1: {1}, 2: {2}}
        self.assertLess(min(dict(margins(f, r, possible)).values()), 0)
        # A perfect matching of three negatives already forces cost three.
        self.assertTrue(all(t not in possible[s] for s, t in [(0, 2), (1, 0), (2, 1)]))

    def test_frozen_bounds_and_independent_count_digests(self):
        proofs = list(map(json.loads, (ARTIFACT / "rectangles.jsonl").read_bytes().splitlines()))
        bounds = list(map(json.loads, (ARTIFACT / "margins.jsonl").read_bytes().splitlines()))
        self.assertEqual(len(proofs), 5)
        self.assertEqual(len(bounds), len(proofs))
        rows = json.loads((ARTIFACT / "compact/manifest.json").read_bytes())
        direct = {r["label"]: r["typed"] for r in rows["cases"]}
        expected = [("forward", 3), ("reverse", 0), None, ("reverse", 1), ("forward", 2)]
        for case, bound, target in zip(proofs, bounds, expected):
            self.assertEqual(case["nt"], rows["nt"])
            self.assertEqual(bound["nt"], rows["nt"])
            self.assertEqual(case["label"], bound["label"])
            self.assertEqual(count(case["answer"]), direct[case["label"]])
            self.assertEqual(case["paired"]["events"], 2 * case["optimum"])
            self.assertEqual(case["labelled"]["events"], 2 * case["optimum_label"])
            self.assertLessEqual(case["matching"]["events"], 2 * case["optimum_label"])
            self.assertEqual(case["pairs"], case["sources"] * case["targets"])
            valid = None
            for direction in ["forward", "reverse"]:
                record = bound[direction]
                self.assertEqual(record["positives"], case["positive_pairs"])
                self.assertEqual(record["cost"], case[direction])
                self.assertEqual([r["depth"] for r in record["evidence"]], list(DEPTHS))
                for event in record["evidence"]:
                    if event["margin"] >= 0:
                        self.assertEqual(case["optimum_label"], record["cost"])
                        self.assertEqual(case["optimum"], record["cost"])
                        valid = valid or (direction, event["depth"])
            self.assertEqual(valid, target)


if __name__ == "__main__":
    unittest.main()
