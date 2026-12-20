"""Validate capped trial accounting and replay size calibration without a database."""
from copy import deepcopy
import gzip
from pathlib import Path
import unittest

from audit_pack import encoded, parse, pack
import http_drain
import http_drain_estimate as model
import http_drain_report as reporter
import run
from test_audit import Campaign, SECRET, write


class Trial(Campaign):
    def setUp(self):
        super().setUp()
        base = self.receipts(suite="full")
        meta = base["receipt.json"]
        meta["boot"] = "dd5f42f8-e99c-413f-bb17-0be3e431a153"
        meta["timestamp"] = "2026-01-01T00:00:00Z"
        del meta["binaries"]["ids"]
        rows = [r for r in base["samples.jsonl"] if r["mode"] == "http"]
        leaves = [r for r in base["cgroups.jsonl"] if r["mode"] == "http"]
        rows[3].update(status="oversized_bytes", worker_exit=None)
        rows[3]["cgroup"].update(oom_delta=0, oom_kill_delta=0)
        leaves[0]["reason"] = "oversized_bytes"
        leaves[0]["final"].update(oom=0, oom_kill=0)
        base["samples.jsonl"], base["cgroups.jsonl"] = rows, leaves
        base["coverage.json"] = run.coverage(self.queries["full"], {"http": {r["case"]: r for r in rows}})
        write(self.tl, base)
        self.trial = deepcopy(base)
        self.trial["receipt.json"]["http_drain"] = http_drain.policy()
        self.trial["cgroups.jsonl"] = [dict(leaves[1], start=1)]
        for row in self.trial["samples.jsonl"]:
            row["start"] = 1
        self.result = self.trial["samples.jsonl"][3]
        self.result.pop("worker_exit")
        self.result.update(aborted=False, drain=dict(reason="complete", cap_wall_ns=3, discard_ns=7, payload_bytes=1))
        self.other = self.root / "other"
        self.other.mkdir()

    def test_clean_reuse_is_incomplete_and_preserves_next_answer(self):
        write(self.other, self.trial)
        result = reporter.report(self.tl, self.other)
        self.assertEqual(result["changes"], {})
        self.assertEqual(result["reasons"], {"complete": 1})
        self.assertEqual(result["control"]["starts"], 2)
        self.assertEqual(result["trial"]["starts"], 1)
        self.assertEqual(result["shared"]["counts"]["match"], 4)
        self.assertNotIn(SECRET, encoded(result).decode())
        with self.assertRaisesRegex(ValueError, "experimental drain"):
            pack(self.other)

    def test_reject_partial_receipts_and_control_drift(self):
        for key, value in (("reason", "unknown"), ("payload_bytes", http_drain.LIMIT + 1),
                           ("payload_bytes", 0), ("discard_ns", 9), ("unknown", SECRET)):
            altered = deepcopy(self.result)
            altered["drain"][key] = value
            with self.assertRaises(ValueError):
                reporter.validate_record(altered)
        for change in (dict(aborted=True), dict(typed=[1, "0" * 64]), dict(worker_exit=0),
                       dict(cgroup=dict(oom_delta=1, oom_kill_delta=0))):
            with self.assertRaises(ValueError):
                reporter.validate_record({**self.result, **change})
        self.trial["receipt.json"]["memory_mib"] *= 2
        write(self.other, self.trial)
        with self.assertRaisesRegex(ValueError, "different controls"):
            reporter.report(self.tl, self.other)

    def test_oversized_without_recovery_record_must_restart(self):
        self.result.pop("drain")
        with self.assertRaisesRegex(ValueError, "unexplained reuse"):
            reporter.validate_record(self.result)


class Calibration(unittest.TestCase):
    def test_pinned_size_estimate(self):
        root = Path(__file__).resolve().parents[2] / "results/crj-http-drain"
        data = parse(gzip.decompress((root / "observed.json.gz").read_bytes()))
        result = model.report(data)
        self.assertEqual(encoded(result), (root / "estimate.json").read_bytes())
        self.assertEqual(result["estimate"]["targets"], 531)
        self.assertEqual(result["estimate"]["median_count"], 85)
        self.assertEqual(result["estimate"]["abstain"], ["opts/373"])
        self.assertEqual(len(result["impossible_even_empty_rows"]), 31)
        self.assertFalse(set(result["impossible_even_empty_rows"]) & set(result["estimate"]["median_cases"]))

    def test_model_can_only_learn_from_bodies_inside_the_simulated_cutoff(self):
        cases = {f"test/{i}": [2000, "ok", 900, 500] for i in range(10)}
        widths = dict.fromkeys(cases, 1)
        cases["test/0"] = [4000, "ok", 1800, 12]
        cases["test/1"] = [4000, "ok", 3000, 17]
        result = model.candidates(cases, widths, 1000, 1000)
        self.assertEqual(result["train"], 8)
        self.assertEqual(result["median_count"], 2)
        self.assertEqual(result["true_positives"], 1)
        self.assertEqual(result["false_positives"], 1)


if __name__ == "__main__":
    unittest.main()
