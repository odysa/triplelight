"""Recompute all private capture commitments that can be checked from public panels."""

from collections import Counter
from pathlib import Path
import unittest

from audit_pack import parse
from factor_scope import digest

RESULTS = Path(__file__).resolve().parents[2] / "bench/results"


def load(name):
    raw = (RESULTS / name).read_bytes()
    return digest(raw), parse(raw)


class ConfirmCounts(unittest.TestCase):
    def test_references_and_outcomes(self):
        plan_pin, plan = load("wd-product-reference/registration.json")
        key, checks = load("wd-product-reference/checks.json")
        self.assertEqual(key, "95bda11ccd82e7109dce8989ca189aec67d11ab04a34a9418e8eebddeb59f642")
        self.assertEqual(checks["registration"], plan_pin)
        self.assertEqual(checks["panels"].keys(), plan["panels"].keys())
        total = 0
        for name, panel in checks["panels"].items():
            first, source = load(f"wd-{name}-products/report.json")
            self.assertEqual(panel["original"], first)
            self.assertEqual(panel["archive"], source["archive"])
            self.assertEqual(panel["receipts"], source["receipts"])
            expected = plan["panels"][name]["overall"]
            self.assertEqual(expected["bands"], {k: v["assigned"] for k, v in panel["bands"].items()})
            total += expected["assigned"]
            all_cases = panel["all"]
            self.assertEqual(all_cases["assigned"], expected["assigned"])
            for group in ("origins", "tiers", "bands"):
                items = list(panel[group].values())
                self.assertEqual(sum(r["assigned"] for r in items), expected["assigned"])
                for field in ("transitions", "paired_scalars"):
                    self.assertEqual(sum((Counter(v[field]) for v in items), Counter()), all_cases[field])
                    self.assertEqual(sum(all_cases[field].values()), expected["assigned"])
                for field in ("outcomes", "routes"):
                    for mode, dist in all_cases[field].items():
                        self.assertEqual(sum(dist.values()), expected["assigned"])
                        self.assertEqual(sum((Counter(v[field][mode]) for v in items), Counter()), dist)
                        self.assertNotIn("mismatch", dist)
            self.assertNotIn("different", all_cases["paired_scalars"])
        self.assertEqual(total, plan["assigned"])
