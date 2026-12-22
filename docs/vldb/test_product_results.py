"""Cross-check public result margins, trigger status and immutable archive links."""

from collections import Counter
from pathlib import Path
import unittest

from audit_pack import parse
from factor_scope import digest

ROOT = Path(__file__).resolve().parents[2] / "bench/results"


def read(name, file):
    raw = (ROOT / name / (file + ".json")).read_bytes()
    return digest(raw), parse(raw)


class Trial(unittest.TestCase):
    def registered(self, name, pin):
        key, plan = read(name, "schedule")
        actual, report = read(name, "report")
        self.assertEqual(actual, pin)
        self.assertEqual(plan["worker"], report["worker"]["revision"])
        return key, plan, report

    def verify(self, name, pin, groups, fields):
        key, plan, report = self.registered(name, pin)
        overall = report["aggregate"]
        self.assertEqual(report["schedule"], key)
        self.assertEqual(plan["scope"], read(name, "scope")[0])
        self.assertEqual(report["conflicts"], 0)
        self.assertEqual(overall["assigned"] * len(plan["controls"]), plan["attempts"])
        self.assertEqual(set(plan["controls"]), set(overall["modes"]))
        for group in groups:
            panels = list(report[group].values())
            self.assertEqual(overall["assigned"], sum(p["assigned"] for p in panels))
            for part in [overall] + panels:
                self.assertEqual(part["assigned"], sum(part["transitions"].values()))
                if "comparisons" in part:
                    self.assertEqual(part["assigned"], sum(part["comparisons"].values()))
                for row in part["modes"].values():
                    self.assertEqual(row["attempts"], part["assigned"])
                    for field in fields:
                        self.assertEqual(sum(row[field].values()), part["assigned"])
                    for field in ("snapshot", "independent", "index"):
                        self.assertFalse({"mismatch", "contradiction"} & row.get(field, {}).keys())
            for mode in plan["controls"]:
                for field in fields:
                    rows = [Counter(p["modes"][mode][field]) for p in panels]
                    self.assertEqual(sum(rows, Counter()), overall["modes"][mode][field])
        return report

    def test_unary_components(self):
        report = self.verify("wd-terminal-products", "8030a91810d4ac3ada531b25646b677e6cee80890bc3b14ee88d311794262d99", ("tiers", "widths"),
                             ("status", "shutdown", "strategy", "snapshot", "independent"))
        explicit = report["aggregate"]["modes"]["wide"]
        self.assertEqual(explicit["activations"], explicit["strategy"].get("wide", 0))

    def test_guarded_components(self):
        report = self.verify("wd-guarded-products", "4e70bf5a03bb5b3f484a762eccd1db571a6c93b58ce9bd33b34ba07f6d1b61ef", ("tiers",),
                             ("statuses", "shutdown", "routes", "index", "independent"))
        self.assertEqual(report["previous"]["primary"]["archive"], read("wd-terminal-products", "report")[1]["archive"])
        self.assertEqual(report["previous"]["earlier"], read("optional-rematch", "report")[1]["archive"])

    def test_optional_retry(self):
        pin, plan, report = self.registered("optional-rematch", "2b831548d4ba7a8c762ce51ec021f438669a09a86234a3d8474e7132b89742a1")
        self.assertEqual(report["sequence"]["plan"], pin)
        self.assertEqual(report["original"], plan["prior"])
        self.assertEqual(report["attempts"], plan["attempts"])
        self.assertEqual(sum(report["outcomes"].values()), plan["attempts"])
        self.assertEqual(sum(report["independent"].values()), plan["attempts"])
        self.assertEqual(sum(report["blank"]["outcomes"].values()), 3)
        self.assertEqual(set(report["modes"]), set(plan["controls"]))
        self.assertEqual(sum(report["agreement"].values()) * len(plan["controls"]), plan["attempts"])
        first = read("wd-terminal-products", "report")[1]
        self.assertEqual(report["sequence"]["primary"]["worker"], first["worker"])
        self.assertEqual(report["sequence"]["primary"]["archive"], first["archive"])
