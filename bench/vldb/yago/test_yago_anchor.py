"""Check archived receipts, frozen workloads, adversarial schedules and failure visibility."""
from hashlib import sha256
import json
from pathlib import Path
import unittest

from yago_anchor import index
from yago_cases import SUB
from yago_family import probes_at, read
from yago_marker_report import report, validate
from yago_scope import marker
from crj.twolabel.anchor_family import SIZES, outcome

ROOT = Path(__file__).resolve().parents[2] / "results/system-yago-v3"


class Scope(unittest.TestCase):
    def test_fixed_iri_on_matching_positive_path(self):
        probes = probes_at(ROOT)
        self.assertEqual(list(probes), [f"sibling-{i}" for i in range(21, 41)])
        q = probes["sibling-21"]
        self.assertIn(f"?s <{SUB}> <{marker(q)}>", q)
        for changed in [q.replace(SUB, "urn:other", 1), q.replace(">+", ">*"), q.replace("?s", "?x", 1),
                        q.replace("<" + marker(q) + ">", "?unbound"), q.replace(" . ", " . FILTER(false) . ", 1)]:
            with self.assertRaises(ValueError):
                marker(changed)

    def test_protocol_digest_and_references(self):
        for name, digest in [("protocol", "9527e678635aabd82403491d49375b0b8a13a5dab203e38455fdab6978e90530"),
                             ("queries", "75a4110dbbdc54206c5680c26f05c94b0e4aec6efd2b6f2cf3883cf8ae0122bd")]:
            self.assertEqual(sha256((ROOT / (name + ".json")).read_bytes()).hexdigest(), digest)
        self.assertEqual(read(ROOT / "manifest.json")["exceptions"], {"arq": {}, "ox": {}})


class MarkerReceipts(unittest.TestCase):
    def test_all_queries_and_regressions(self):
        summary = report(ROOT)
        self.assertEqual(summary, read(ROOT / "summary.json"))
        self.assertEqual(summary["classes"]["marker"]["strict_mixed"], 6)
        first, next_set = summary["original"], summary["subsequent"]
        self.assertEqual(first["two_marker"]["matched"]["saves"], 18)
        self.assertEqual(next_set["two_marker"]["matched"]["saves"], 14)
        self.assertEqual(next_set["two_marker"]["matched"]["regression_events"], {"sibling-26": 6})
        self.assertEqual(next_set["two_marker"]["plain"]["regression_events"], {"sibling-26": 22})

    def test_reject_corrupt_prefixes(self):
        row = index(ROOT / "profiles.jsonl")["sibling-26"]
        trial = row["runs"]["two_marker"]["matched"]
        self.assertEqual(trial["reverse"], [150, 2806])
        trial["reverse"][0] += 1
        with self.assertRaisesRegex(ValueError, "online lengths"):
            validate(row)

    def test_split_family(self):
        rows = list(map(json.loads, (ROOT / "split.jsonl").read_bytes().splitlines()))
        self.assertEqual([(x["decoys"], x["n"]) for x in rows], [(k, n) for k in (1, 2) for n in SIZES])
        for row in rows:
            n, k = row["n"], row["decoys"]
            self.assertEqual(row["full"], (k + 4) * n)
            for key, runs in row["ablations"].items():
                if key == "both":
                    self.assertEqual(runs["cost"], row["full"])
                else:
                    self.assertGreaterEqual(runs["cost"], n**2)
                for value in runs.values():
                    self.assertTrue(runs["cost"] <= value <= 2 * runs["cost"])
            if n <= 8:
                self.assertEqual(outcome(n, k), row)


if __name__ == "__main__":
    unittest.main()
