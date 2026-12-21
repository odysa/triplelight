"""Check the universal cold-read certificate against all small subsets and the public physical inputs."""

from copy import deepcopy
from fractions import Fraction
from pathlib import Path
from random import Random
import unittest

from demand_barrier import certify, minimum_difference, paths, summarize
from demand_exhaust import subsets
from demand_inputs import Scene, inputs, validate, workload
from demand_profile import unpack


class Traffic(unittest.TestCase):
    def test_all_subsets_against_linear_certificate(self):
        rng = Random(24531)
        for _ in range(60):
            n = rng.randint(2, 7)
            widths = [rng.randint(27, 210) for i in range(n)]
            donors = [rng.randint(27, 210) for i in range(n + 1)]
            offers = {i: (i, i + 1) for i in range(n) if i == 0 or rng.randrange(4)}
            scene = Scene(tuple(widths), tuple(donors), offers, frozenset())
            proof = summarize(scene, dict(scatter=list(range(n)), links=[]), "unlimited")
            ratios = []
            for choice in subsets(offers):
                if choice:
                    union = {d for i in choice for d in offers[i]}
                    ratios.append(Fraction(sum(donors[d] for d in union), sum(widths[i] - 22 for i in choice)))
            self.assertEqual(min(ratios), Fraction(*proof["ratio"]))
            runs = paths(scene, {"links": []}, "unlimited")
            self.assertLess(minimum_difference(scene, runs, min(ratios) + 1), 0)

    def test_non_interval_or_repeated_donors_are_rejected(self):
        profile = dict(scatter=[0, 1, 2], links=[])
        for offers in ({0: (0, 2)}, {0: (0, 1), 1: (0, 1)}, {i: (1,) for i in range(3)}):
            source = Scene((120, 120, 120), (90, 90, 90), offers, frozenset())
            with self.assertRaises(ValueError):
                paths(source, profile, "unlimited")

    def test_short_component_proof_declines_discontinuous_ranks(self):
        scene = Scene((30, 60, 30), (300, 300, 300), {0: (0, 1), 2: (1, 2)}, frozenset())
        summary = summarize(scene, dict(scatter=[0, 1, 2], links=[]), "unlimited")
        self.assertFalse(summary["contiguous"])
        self.assertFalse(summary["price_certificate"])


class Receipts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        archive = Path(__file__).resolve().parents[2] / "results/system-yago-v8/profile.json.gz"
        cls.records = unpack(archive)
        cls.sources = {k: (v, p) for k, v, p in inputs(cls.records)}

    def test_replay_all_qualifying_paths(self):
        expected = {"compact": (199, 641, [15875, 14736]), "expanded": (1158, 11606, [15224, 14429]),
                    "sp2": (95910, 179119, [77, 81])}
        for key, (strict, ideal, ratio) in expected.items():
            receipt = certify(*self.sources[key])
            self.assertTrue(receipt["strict_deficit"])
            check = receipt["permissions"]
            self.assertEqual(check["strict"]["intervals"], strict)
            all_donors = check["unlimited"]
            self.assertEqual(all_donors["intervals"], ideal)
            self.assertEqual(all_donors["ratio"], ratio)
            self.assertEqual(all_donors["price_certificate"], key != "sp2")
            self.assertGreater(Fraction(*check["strict"]["free"]["ratio"]), 1)
            self.assertEqual(all_donors["free"]["wins"], 8860 if key == "sp2" else 0)
            if key == "sp2":
                self.assertEqual([t["replaced"] - t["donor"] for t in all_donors["winners"]], [6, 28, 6])

    def test_immutable_sources(self):
        with self.assertRaises(ValueError):
            list(inputs(dict(self.records, sources={"sp2": "0" * 64})))

    def test_invalid_inputs_decline(self):
        scene, profile = self.sources["compact"]
        malformed = deepcopy(profile)
        malformed["scatter"][0] = malformed["scatter"][1]
        with self.assertRaises(ValueError):
            validate(scene, malformed)
        malformed = deepcopy(profile)
        malformed["links"].append(0)
        with self.assertRaises(ValueError):
            validate(scene, malformed)
        malformed = deepcopy(profile)
        malformed["requests"]["predicate"] = [[0, len(scene.primary), 2]]
        with self.assertRaises(ValueError):
            validate(scene, malformed)
        malformed = deepcopy(profile)
        malformed["requests"]["packet"].pop()
        with self.assertRaises(ValueError):
            workload(malformed, "packet", len(scene.primary))
