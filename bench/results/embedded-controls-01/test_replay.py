"""Public embedded release checks. All mutations are in memory."""
from importlib import util
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch


HERE = Path(__file__).resolve().parent
RECEIPT, SUMMARY = HERE / "receipt.json", HERE / "summary.json"
PIN = "82fed6feeaec82ea21c18409f5ac8c5d6ff2124158f0e7aa919b7ef283325914"
SPEC = util.spec_from_file_location("embedded_controls_replay", HERE / "replay.py")
replay = util.module_from_spec(SPEC)
SPEC.loader.exec_module(replay)
DELETE = object()


def check(pin=PIN):
    argv = ["replay.py", str(RECEIPT), "--sha256", pin, "--check", str(SUMMARY)]
    with patch.object(sys, "argv", argv):
        replay.main()


class EmbeddedReceipt(unittest.TestCase):
    def test_release(self):
        check()
        report = json.loads(SUMMARY.read_bytes())
        self.assertEqual(report["receipt_sha256"], PIN)
        self.assertTrue(report["audit_valid"] and report["artifacts_pinned"])
        self.assertFalse(report["all_strict"])
        self.assertEqual(report["by_track"], {"embedded": dict(
            assigned=792, audited=792, completed=752, wrong=32, error=4, blocked=4)})
        self.assertEqual(report["pooled"], report["by_track"]["embedded"])
        self.assertEqual({k: v["assigned"] for k, v in report["by_suite"].items()}, {
            "bsbm": 60, "bi11": 60, "lubm": 60, "watdiv": 20, "lubm100": 112,
            "bsbm100m": 160, "bsbm-pc28500": 160, "watdiv-sf100": 160})

    def test_sensitivity_does_not_regrade_or_retime(self):
        report = replay.summarize(json.loads(RECEIPT.read_bytes()))
        self.assertEqual(report["sensitivity"], {
            "exact_numeric": dict(assigned=180, audited=180, strict_completed=140,
                                  diagnostic_completed=160, recovered_wrong=20),
            "ignore_order": dict(assigned=320, audited=320, strict_completed=320,
                                 diagnostic_completed=320, recovered_wrong=0)})
        first = report["panels"]["embedded-bsbm"]["phases"]["first"]
        pair = next(p for p in first["pairs"] if p["baseline"] == "triplelight-rust"
                    and p["peer"] == "pyoxigraph")
        self.assertEqual(pair["exact_numeric"], dict(requested=6, common=6, tl_only=0, peer_only=0, neither=0))
        strict = pair["strict"]
        self.assertEqual((strict["common"], strict["tl_only"]), (4, 2))
        self.assertEqual((strict["tl"]["n"], strict["tl"]["sum_ns"]), (4, 97_218_085))
        self.assertEqual((strict["peer"]["n"], strict["peer"]["sum_ns"]), (4, 5_342_830_125))

    def bad_bytes(self, message, receipt, summary, pin=PIN):
        files = {RECEIPT: receipt, SUMMARY: summary}
        with patch.object(Path, "read_bytes", lambda p: files[p]), self.assertRaisesRegex(ValueError, message):
            check(pin)

    def test_receipt_pin_binds_order_scope_and_diagnostic_observations(self):
        # Generic replay can describe other scopes. Even a consistent new summary cannot change this release.
        for mutation in ("swap", "omit", "recover"):
            with self.subTest(mutation=mutation):
                doc = json.loads(RECEIPT.read_bytes())
                panels = doc["panels"]
                rows = panels["embedded-bi11"]["calls"]["first"]["pyoxigraph"]
                if mutation == "swap":
                    rows[0], rows[1] = rows[1], rows[0]
                elif mutation == "omit":
                    del panels["embedded-lubm100"]
                else:
                    self.assertEqual((rows[2][0], rows[2][2]), ("wrong", False))
                    rows[2][2] = True
                forged = replay.encode(replay.summarize(doc))
                self.bad_bytes("receipt SHA-256", replay.encode(doc), forged)

    def test_summary_drift_and_duplicate_json_fields(self):
        raw, original = RECEIPT.read_bytes(), SUMMARY.read_bytes()
        for field in ("assigned", "recovered_wrong"):
            with self.subTest(field=field):
                report = json.loads(original)
                if field == "assigned":
                    del report["pooled"][field]
                else:
                    report["sensitivity"]["exact_numeric"][field] += 1
                self.bad_bytes("summary drift", raw, replay.encode(report))
        duplicate = b'{"audit_valid":false,' + raw[1:]
        self.bad_bytes("noncanonical", duplicate, original, replay.sha(duplicate))

    def reject(self, reason, *path, value=DELETE):
        with self.subTest(path=path, reason=reason):
            doc = obj = json.loads(RECEIPT.read_bytes())
            for key in path[:-1]:
                obj = obj[key]
            if value is DELETE:
                del obj[path[-1]]
            else:
                obj[path[-1]] = value
            with self.assertRaisesRegex(ValueError, reason):
                replay.summarize(doc)

    def test_missing_slots_and_forged_panel_state(self):
        p = ("panels", "embedded-bi11")
        self.reject("roster", *p, "calls", "warm")
        self.reject("arm inventory", *p, "calls", "first", "pyoxigraph")
        self.reject("incomplete call roster", *p, "calls", "warm", "duckdb-triples", 1)
        self.reject("stage count", *p, "stages", "triplelight-python", "worker", 0)
        self.reject("panel state", *p, "state", value="verified")
        self.reject("audit scope", *p, value={"state": "unissued"})
        self.reject("missing release digests", "artifact_sha256", "wheel")

    def test_omitted_panel_keeps_its_denominator(self):
        doc = json.loads(RECEIPT.read_bytes())
        doc["audit_valid"] = False
        doc["panels"]["embedded-lubm"] = {"state": "missing"}
        report = replay.summarize(doc)
        self.assertEqual(report["pooled"], dict(assigned=792, audited=732, missing=60,
                                                completed=704, wrong=20, error=4, blocked=4))
        rule = report["sensitivity"]["exact_numeric"]
        self.assertEqual((rule["assigned"], rule["audited"]), (180, 120))

    def test_invalid_recovery_and_clocks(self):
        p = ("panels", "embedded-bi11", "calls")
        self.reject("invalid sensitivity", *p, "first", "pyoxigraph", 0, 2, value=False)
        self.reject("invalid sensitivity", *p, "first", "pyoxigraph", 2, 2, value=1)
        self.reject("unregistered sensitivity", *p, "warm", "duckdb-triples", 1, 2, value=True)
        self.reject("unregistered sensitivity", "panels", "embedded-lubm100", "calls",
                    "first", "triplelight-python", 0, 2, value=True)
        self.reject("untimed verdict", *p, "warm", "duckdb-triples", 1, 1, value=1)
        self.reject("integer outside", *p, "first", "pyoxigraph", 0, 1, value=True)

    def test_unknown_text_and_packet_reuse(self):
        p = ("panels", "embedded-bi11")
        self.reject("receipt fields", "notes", value="unexpected")
        self.reject("panel schema", *p, "query", value="unexpected")
        self.reject("digest", *p, "labels_sha256", value="unexpected")
        self.reject("unknown metric", *p, "stages", "triplelight-rust", "worker", 0, "log", value="unexpected")
        self.reject("call state", *p, "calls", "first", "pyoxigraph", 0, 0, value="unexpected")
        other = json.loads(RECEIPT.read_bytes())["panels"]["embedded-lubm"]
        self.reject("repeated packet", *p, "packet_sha256", value=other["packet_sha256"])


if __name__ == "__main__":
    unittest.main()
