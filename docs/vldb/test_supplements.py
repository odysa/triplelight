"""Rebuild the denominators in the external-controls and streaming paragraphs."""

from pathlib import Path
import json
from statistics import geometric_mean
import unittest


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1] / "bench/results"
PAPER = " ".join((HERE / "paper.md").read_text(encoding="utf-8").split())
SCOPE = PAPER[
    PAPER.index("A separate [streaming build]") : PAPER.index("## 7. Related work")
]


def load(name):
    return json.loads((ROOT / name / "report.json").read_bytes())


class SupplementalEvidence(unittest.TestCase):
    def test_coverage(self):
        original = load("system-peers-01/first")
        repaired = load("system-peers-01/repair")
        self.assertEqual(original["boot_sha256"], repaired["boot_sha256"])
        key = "base/candidate"
        cases = set(original["latency_ratios"][key]["strict"]["by_case"])
        self.assertEqual(len(cases), 63)
        self.assertEqual(len({k.split("/")[0] for k in cases}), 7)
        for run in (original, repaired):
            self.assertEqual(run["split"], "train")
            self.assertEqual(
                set(run["servers"]),
                {"base", "candidate", "fuseki", "oxigraph", "qlever", "virtuoso"},
            )
            eligible = {}
            for name, server in run["servers"].items():
                self.assertEqual(server["assigned_cases"], len(cases))
                self.assertLessEqual(set(server["excluded"]), cases)
                eligible[name] = cases.difference(server["excluded"])
                self.assertEqual(len(eligible[name]), server["eligible_cases"])
            ratios = run["latency_ratios"][key]
            pairs = eligible["base"] & eligible["candidate"]
            shared = set.intersection(*eligible.values())
            self.assertEqual(run["all_six_cases"], len(shared))
            per_case = ratios["strict"]["by_case"]
            self.assertEqual(set(per_case), pairs)
            if run is original:
                self.assertFalse(shared)
                self.assertIsNone(ratios["all_six"])
                continue
            restricted = {case: per_case[case] for case in shared}
            self.assertEqual(restricted, ratios["all_six"]["by_case"])
            self.assertEqual(len(shared), 8)
            self.assertEqual(sum(k.endswith("/intersection-select") for k in shared), 6)
            self.assertEqual(sum(x < 1 for x in per_case.values()), 9)
            full = geometric_mean(per_case.values())
            common = geometric_mean(restricted.values())
            self.assertIn(f"{full:.3f} on {len(pairs)} paired cases", SCOPE)
            self.assertIn(f"{common:.3f} on that subset", SCOPE)

    def test_streaming(self):
        run = load("unified-stream-01")
        stats = run["grammar"]
        before = stats["declined_wall_ns"]
        after = stats["fallback_wall_ns"]
        self.assertEqual(before + after, stats["verification_wall_ns"])
        self.assertEqual(stats["verification"]["distinct"], 100_000_000)
        self.assertIn(f"{stats['build_rss_bytes'] / 2**30:.2f} GiB peak RSS", SCOPE)
        self.assertIn(f"{stats['surviving_runs_bytes'] / 1e6:.0f} MB of scratch", SCOPE)
        self.assertIn(f"declined after {before / 1e9:.0f} s", SCOPE)
        self.assertIn(f"then took {after / 1e9:,.0f} s", SCOPE)
        self.assertEqual(len(run["strips"]), 4)
        for strip in run["strips"].values():
            self.assertLess(strip["build_rss_bytes"], 47 * 2**20)
        summary = run["summary"]
        self.assertIn(
            f"{summary['equal_complete_scans']} scans and {summary['equal_samples']} probes",
            SCOPE,
        )
