"""The recommended run includes refusals, cold starts and warm samples."""
from pathlib import Path
import tempfile
import unittest

from open_ablation import POLICIES, PROFILES, generate, plan
from open_metrics import check_event


class OpenAblation(unittest.TestCase):
    def test_attempt_schedule(self):
        with tempfile.TemporaryDirectory() as tmp:
            queries = {name: len(generate(Path(tmp) / name, **profile)["cases"])
                       for name, profile in PROFILES.items()}
        self.assertEqual(queries, {"default": 28, "pressure": 5})
        jobs = list(plan(PROFILES, ["ids", "http"], [1, 8], ["diagnostics", "timed"]))
        self.assertEqual(len(set(jobs)), 14)
        diagnostics = sum(queries[p] for p, _, _, s in jobs if s == "diagnostics")
        timing = sum(queries[p] for p, _, _, s in jobs if s == "timed")
        self.assertEqual(diagnostics * len(POLICIES), 1056)
        self.assertEqual(timing * len(POLICIES) * 2 * 2 * (1 + 3), 9728)

    def test_zero_active_and_attempted_fallback(self):
        answer = dict(rows=10, suffix=10, overlap=0, step=3,
                      work=dict(active_rows=0, pivot_values=0, residual_values=0, max_active=0))
        event = dict(strategy="open-compact", suffix_edges=10, multiplicity=10,
                     overlap_keys=0, rows=1, pivot_bytes=0, membership_seeks=0,
                     induced_seeks=0, shifted=0, **answer["work"])
        check_event(event, answer, 1)
        check_event(dict(strategy="open-count", fallback=True, suffix_edges=10), answer, 1)
        for corrupt in (dict(strategy="unknown", fallback=True), dict(shifted=-1), dict(rows=True),
                        dict(shifted=193), dict(induced_seeks=-1), dict(max_active=1)):
            with self.assertRaises(ValueError):
                check_event(dict(event, **corrupt), answer, 1)
