"""Check the worker repeats, arithmetic and exposure of unfavorable relay results."""
from copy import deepcopy
from fractions import Fraction
import unittest

import posting_relay as relay
from corpus_deferred import ORDER, RESULTS, encoded
from posting_receipts import read

ROOT = RESULTS / "crj-posting-relay"


class ResidualWork(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.receipt = read(ROOT / "ledger.json.gz")
        cls.result = relay.report(cls.receipt)
        cls.meeting = cls.result["pricing"]["meeting"]

    def test_exact_replay_and_coverage(self):
        self.assertEqual(encoded(self.result), (ROOT / "report.json").read_bytes())
        self.assertEqual(len(self.result["totals"]), 8)
        for summary in self.result["totals"].values():
            self.assertEqual((summary["checked"], summary["result_rows"]), (10, 732075))
        for mode in ("paired", "meeting"):
            effects = self.result["effects"][f"closure-{mode}/relay-{mode}"]
            self.assertEqual(effects["tied"]["events"], ["c2rpqs/234", "c2rpqs/124"])
            self.assertEqual(effects["increased"]["events"], [])
        self.assertEqual(self.result["effects"]["relay-meeting/seal-meeting"]["increased"]["events"],
                         ["c2rpqs/143", "c2rpqs/123"])

    def test_aggregate_and_individual_crossovers(self):
        test = self.meeting
        table = test["events_seeks"]
        arms = relay.MEETING + relay.SEALS
        line = "relay-meeting"
        self.assertIsNone(test["best_every_query"][line])
        for s in relay.SEALS:
            self.assertEqual(test["best_total"][s]["lower"], (22506, 102695))
            self.assertEqual(test["best_every_query"][s]["lower"], (30317, 133408))
        limits = test["best_per_query"]
        self.assertEqual(limits["c2rpqs/123"][line]["upper"], (3, 188))
        self.assertTrue(all(limits["c2rpqs/234"][a]["upper"] is None for a in arms))
        # Evaluate rational ties and neighboring prices directly on the per-query rows.
        for p in (Fraction(0), Fraction(3, 188), Fraction(22506, 102695), Fraction(30317, 133408), Fraction(1)):
            costs = {a: sum(q[a][0] + p * q[a][1] for q in table.values()) for a in arms}
            winners = [a for a in arms if costs[a] == min(costs.values())]
            expected = ([line] if p <= Fraction(22506, 102695) else []) + (
                list(relay.SEALS) if p >= Fraction(22506, 102695) else [])
            self.assertEqual(winners, expected)

    def test_deletion_sensitivity_and_local_alternatives(self):
        omitted = self.meeting["omit_one"]
        self.assertEqual(list(omitted), list(ORDER))
        self.assertEqual([k for k, r in omitted.items() if r["best_total"]["relay-meeting"] is None],
                         ["c2rpqs/143"])
        self.assertEqual(omitted["c2rpqs/143"]["totals"]["seal-meeting"], [12073, 2444])
        self.assertEqual(omitted["c2rpqs/143"]["totals"]["relay-meeting"], [13000, 13000])
        first, second, *rest = self.meeting["charged_limit"]
        self.assertEqual((first["min_bytes"], second["min_bytes"]), (760970040, 762018616))
        self.assertEqual(first["fixed"], ["relay-meeting"])
        self.assertIsNone(first["best_even_against_local_choices"]["relay-meeting"])
        self.assertEqual(rest[-1]["best_total"], self.meeting["best_total"])

    def test_reject_false_provenance_work_and_memory(self):
        for issue in ("workers", "missing", "answer", "fixed", "charge", "seek", "relay", "closure", "repeat"):
            data = deepcopy(self.receipt)
            runs = data["runs"]["relay1"]
            r = runs["relay-meeting"]["rows"][5]
            if issue == "workers":
                data["binary_sha256"]["relay1"] = "f" * 64
            elif issue == "missing":
                del runs["closure-meeting"]
            elif issue == "answer":
                r["typed"][1] = "0" * 64
            elif issue == "fixed":
                r["raw_log"] = "excluded"
            elif issue == "charge":
                r["input_bytes"] -= 1
            elif issue == "seek":
                r["seeks"] += 1
            elif issue == "relay":
                r["relayed"] = r["pairs"]
            elif issue == "closure":
                runs["closure-paired"]["rows"][1]["relayed"] = 1
            else:
                runs["meeting"]["rows"][5]["edges"] -= 1
            with self.subTest(issue=issue), self.assertRaises(ValueError):
                relay.check(data)


if __name__ == "__main__":
    unittest.main()
