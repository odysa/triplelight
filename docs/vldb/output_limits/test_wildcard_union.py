"""Validate cumulative exposure at the exact delivery boundary and across prior controls."""

from types import SimpleNamespace
import unittest

from . import costs, output_extension, wildcard_union
from ..wildcard import marginals, review
from ..wildcard.test_review import prior, synthetic


class Attribution(unittest.TestCase):
    def test_cumulative_thresholds(self):
        cap = costs.ROWS
        for old, base, low, reason in [
                (prior(), cap, cap + 1, "new_wildcard"),
                (prior(), cap + 1, cap + 1, "new_local"),
                (prior(over=True), cap, cap + 1, "already_over"),
                (prior(cap + 1), cap, cap + 1, "already_over"),
                (prior(witness=(cap + 1, False)), cap, cap + 1, "new_wildcard")]:
            estimates = {"q": dict(baseline=base, lower=low, upper=low + 1)}
            after, _ = review.combine(old, {}, estimates, {}, "test")
            report = wildcard_union.transitions(old, after, estimates)
            self.assertEqual(report["exposure"][reason], 1)
            self.assertEqual(report["exposure"]["new_exact"], 0)

    def test_sharp_small_and_unknown(self):
        for n in (0, 1, costs.ROWS):
            old = prior()
            estimates = {"q": dict(baseline=n, lower=n, upper=n)}
            after, _ = review.combine(old, {}, estimates, {}, "test")
            report = wildcard_union.transitions(old, after, estimates)
            self.assertEqual(report["exposure"], {"new_exact": 1})
            self.assertEqual(output_extension.known(after)[0]["q"].exact, n)

    def test_information_on_synthetic_projection(self):
        probes, _, _ = synthetic()
        width = SimpleNamespace(price=lambda n: dict(checked=1, rows=n))
        report = marginals.assess(probes, [3, 2, 9, 7], {"q": width})
        self.assertEqual(report["assigned"]["global"], 1)
        self.assertEqual(report["assigned"]["interaction"], 0)
        self.assertEqual([r["rows"] for r in report["stages"].values()], [3, 3, 11, 11])


class Published(unittest.TestCase):
    def test_magnitude_boundaries(self):
        from ..wildcard import magnitude
        values = [0, (1 << 64) - 1, 1 << 64, (1 << 128) - 1, 1 << 128]
        profile = magnitude.profile(reversed(values))
        self.assertEqual(profile["over_64"], 3)
        self.assertEqual(profile["over_128"], 1)
        self.assertEqual(profile["excluding_two"], sum(values[:3]))
        self.assertEqual(profile["middle"], 1 << 64)

    def test_committed_evidence(self):
        from ..wildcard import capture
        from audit_pack import parse
        from prepare import digest
        raw = (capture.OUT / "magnitude.json").read_bytes()
        self.assertEqual(digest(raw), "403f90dac7c21a2128e072e660e05f5924050f9b6f51ea41973784d4138d2ce9")
        magnitude = parse(raw)
        self.assertEqual(magnitude["receipt"], parse((capture.OUT / "capture.json").read_bytes()))
        self.assertEqual(sum(s["assigned"] for s in magnitude["shapes"].values()), 73)
        self.assertEqual(sum(s["needs_more_than_u64"] for s in magnitude["shapes"].values()), 1)
        wide = magnitude["shapes"]["branches=3 depth=2"]
        self.assertEqual([wide["max_" + k + "_bits"] for k in ("baseline", "lower", "upper")], [15, 82, 84])
        raw = (capture.OUT.parent / "wd-output-limits/wildcard.json").read_bytes()
        self.assertEqual(digest(raw), "b0f11b24116011a331265d00355495bfb8c800194ca9cd41083803ea156632e1")
        report = parse(raw)
        stages = report["information"]["stages"]
        self.assertEqual(stages["masks"]["rows"], magnitude["counts"]["lower"]["total"])
        self.assertEqual([stages[k]["row_cap"] for k in ("local", "totals", "singles", "masks")], [5, 5, 69, 69])
        self.assertLess(stages["singles"]["rows"], stages["masks"]["rows"])
        self.assertEqual(report["information"]["assigned"]["interaction"], 2)
        self.assertEqual(report["classified"]["exposure"]["new_wildcard"], 51)
        result = report["cumulative"]
        self.assertEqual(result["evidence"]["wildcard_exact"]["parent"], wildcard_union.PARENT)
        reasons = result["corpus"]["reasons"]
        self.assertEqual(sum(reasons.values()), 2658)
        self.assertEqual(result["corpus"]["independent_excluded"], reasons["prior"] + reasons["independent_update"])
        self.assertEqual(result["corpus"]["independent_excluded"], 1269)
        self.assertEqual(result["corpus"]["combined_excluded"], 1299)
        self.assertEqual(result["agreement"]["conflicts"], {})
        self.assertTrue(all(not r["disputes"] for r in result["attempts"].values()))
        for name, rep in result["attempts"].items():
            if name.endswith("-meeting"):
                refusal = rep["statuses"]["memory_limit"]
                self.assertEqual(sum(refusal.values()), 752)
                self.assertEqual(refusal["prior"] + refusal["independent_update"], 628)
