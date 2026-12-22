"""Exhaustive additive observation patterns and counterfactual refusal checks."""

from collections import Counter
from itertools import product
import json
from pathlib import Path
import unittest

from factor_compressed_trials import Request
from factor_scope import digest
from factor_shift import BASIS, TESTS, estimate, forecast, report, score, seal
from factor_shift_counterfactual import totals, translate


def value(seeks, counts, selection="scalar", number=7):
    logical = dict(seeks=seeks, counts=counts, base_probes=seeks + counts, live=4)
    return dict(logical=logical, number=number, selection=selection, status="ok", shutdown="complete")


def patterns(width):
    """Either solve the observed sums or exhibit indistinguishable positive integer prices."""
    edges = list(product(range(width), range(width, 2 * width)))
    weight = {edge: 7 + edge[0] * 3 + edge[1] for edge in edges}
    for mask in range(1 << len(edges)):
        observed = [e for i, e in enumerate(edges) if mask & (1 << i)]
        potential = {0: 0}
        before = 0
        while before < len(potential):
            before = len(potential)
            for a, b in observed:
                if a in potential:
                    potential[b] = weight[a, b] - potential[a]
                elif b in potential:
                    potential[a] = weight[a, b] - potential[b]
        connected = len(potential) == 2 * width
        if connected:
            if any(potential[a] + potential[b] != weight[a, b] for a, b in edges):
                raise AssertionError("inconsistent recovery")
        else:
            alternative = {(a, b): 4 + int(a in potential) - int(b in potential) for a, b in edges}
            if any(alternative[e] != 4 for e in observed) or all(n == 4 for n in alternative.values()):
                raise AssertionError("missing witness for a disconnected pattern")
        yield len(observed), connected


class Shift(unittest.TestCase):
    def test_all_four_by_four_observation_patterns(self):
        counts = Counter(patterns(4))
        self.assertEqual(sum(counts.values()), 65536)
        self.assertEqual(min(n for n, connected in counts if connected), 7)
        self.assertEqual(counts[7, True], 4096)
        self.assertEqual(counts[16, True], 1)

    def test_signed_shifts_and_masked_access(self):
        for a, b, c, d in product(range(4), repeat=4):
            observer = value(a + b, c + d)
            first = value(a + d, c + b)
            other = value(c + b, a + d, "accepted")
            result = estimate(observer, first, other)
            self.assertEqual(score(result, value(c + d, a + b, "accepted")), "exact")
        inputs = dict.fromkeys(BASIS, value(5, 3))
        inputs["joined/packed"] = value(1, 2, "accepted")
        inputs["direct/scalar"] = value(5, 10)
        prediction = forecast(inputs, "direct/packed")
        self.assertEqual(score(prediction, value(1, 9, "accepted")), "exact")
        for expected, candidate in [
            ("total_only", value(2, 8, "accepted")),
            ("different", value(2, 9, "accepted")),
            ("producer_changed", value(1, 9, "declined")),
            ("target_incomplete", dict(status="window")),
            ("target_disagrees", value(1, 9, "accepted", 6)),
        ]:
            self.assertEqual(score(prediction, candidate), expected)
        inputs[TESTS[0]] = value(1, 1)
        with self.assertRaises(ValueError):
            forecast(inputs, "direct/packed")

    def test_refused_controls_and_inactive_roots(self):
        a, b, c = value(2, 3), value(1, 1), value(1, 3, "accepted")
        self.assertEqual(estimate(a, b, dict(status="space")).state, "basis_incomplete")
        self.assertEqual(estimate(a, b, dict(c, number=0)).state, "basis_disagrees")
        self.assertEqual(estimate(a, b, b).state, "negative_prediction")
        self.assertEqual(translate(a, b, c).state, "predicted")
        c["logical"]["base_probes"] -= 1
        self.assertEqual(translate(a, b, c).state, "suffix_changed")
        c["logical"]["live"] += 1
        self.assertEqual(translate(a, b, c).state, "suffix_changed")
        empty = value(0, 0, "ineligible", 0)
        self.assertEqual(score(estimate(empty, empty, empty), empty), "exact")

    def test_per_query_denominators(self):
        job = Request(b"synthetic", "typed", 7, 2)
        sample = value(5, 6)
        controls = {(job, mode): sample for mode in BASIS}
        predictions, signature = seal([job], controls)
        self.assertEqual(len(signature), 64)
        observed = {(job, mode): sample for mode in TESTS}
        observed[job, "follow/auto"] = value(6, 5)
        observed[job, "defer/auto"] = dict(status="space")
        proof = report([job], predictions, observed)
        self.assertEqual(proof["all"]["outcomes"], dict(exact=7, total_only=1, target_incomplete=1))
        self.assertEqual(proof["repeated_settings"]["assigned"], 3)
        self.assertEqual(proof["new_settings"]["assigned"], 6)
        self.assertEqual(proof["all"]["maximum_error"], dict(seeks=1, counts=1, probes=0))
        control = totals([job], controls, {(job, "route"): sample}, "route")
        self.assertEqual(control["scenarios"], dict(predicted=3))
        self.assertEqual(control["observed_ordered"], dict(complete=1, seeks=5, counts=6))
        self.assertEqual(control["conditional_probes"]["direct"], 11)
        controls[job, "defer/scalar"] = dict(status="timeout")
        refused = totals([job], controls, {(job, "route"): sample}, "route")
        self.assertEqual(refused["scenarios"], dict(predicted=2, basis_incomplete=1))
        self.assertEqual(refused["conditional_probes"], {})

    def test_masked_panel_keeps_every_unavailable_prediction(self):
        base = Path(__file__).resolve().parents[2] / "results/optional-shift"
        raw = (base / "commitment.json").read_bytes()
        frozen = json.loads(raw)
        receipt = json.loads((base / "reconstruction.json").read_bytes())
        self.assertEqual(receipt["sealed"], digest(raw))
        self.assertEqual(receipt["capture"], "b42a73c9ffc38bfc01396cd833545c1ec68f1d5ca10bec9d3d027790cd7c7190")
        self.assertEqual(frozen["observed"], 329)
        self.assertEqual(frozen["predictions"], 423)
        self.assertEqual(frozen["controls"], list(BASIS))
        self.assertEqual(frozen["held_out"], list(TESTS))
        results = receipt["results"]
        total = results["all"]
        self.assertEqual(total["outcomes"], {"exact": 396, "basis_incomplete": 27})
        self.assertEqual(total["maximum_error"], dict(seeks=0, counts=0, probes=0))
        for partition in (results["targets"], results["tiers"],
                          [results["repeated_settings"], results["new_settings"]]):
            rows = list(partition.values()) if isinstance(partition, dict) else partition
            self.assertEqual(sum(row["assigned"] for row in rows), frozen["predictions"])
            for key in ("outcomes", "matched_sums", "absolute_error"):
                combined = Counter()
                for row in rows:
                    combined.update(row[key])
                self.assertEqual(dict(combined), total[key])
