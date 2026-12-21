"""Order, provenance, omissions and independent bag checks for contact pressure."""
import copy
import gzip
import json
from pathlib import Path
import unittest

import contact_demo as demo
import contact_pressure as pressure
from test_contact_demo import closure

ROOT = Path(__file__).resolve().parents[2] / "results/crj-contact"


def archive(path):
    return json.loads(gzip.decompress(path.read_bytes()))


class Pressure(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = archive(ROOT / "pressure/ledger.json.gz")

    def test_interleaved_and_gap_controls_match_independent_closure(self):
        for name in ("cap-runs", "cap-row"):
            with self.subTest(name=name):
                self.assertEqual(closure(demo.graph(name)), demo.expected(name))

    def test_exact_source_and_complete_interleaving(self):
        changed = copy.deepcopy(self.data)
        changed["meta"]["workers"]["ranges"]["source"] = "0" * 40
        with self.assertRaisesRegex(ValueError, "revision"):
            pressure.verify(changed)
        with self.assertRaisesRegex(ValueError, "attempt set"):
            pressure.verify(dict(self.data, rows=self.data["rows"][1:]))

    def test_an_omitted_timeout_is_detected(self):
        success = [row for row in self.data["rows"] if row["status"] == "ok"]
        self.assertLess(len(success), len(self.data["rows"]))
        with self.assertRaisesRegex(ValueError, "attempt set"):
            pressure.verify(dict(self.data, rows=success))

    def test_memory_pressure_cannot_hide_a_wrong_charge(self):
        changed = copy.deepcopy(self.data)
        row = next(r for r in changed["rows"] if r["name"] == "billion-runs"
                   and r["version"] == "ranges" and r["memory_mb"] == 128 and r["sweep"] == "row")
        row["dispatch"][0]["contact_index_bytes"] += 1
        with self.assertRaisesRegex(ValueError, "index charge"):
            pressure.verify(changed)

    def test_matching_first_release_controls_are_unchanged(self):
        initial = archive(ROOT / "ledger.json.gz")
        self.assertEqual(initial["meta"]["binaries"], self.data["meta"]["workers"]["links"]["binaries"])
        by_id = {demo.identity(r): r for r in initial["rows"]}
        measured = 0
        for r in self.data["rows"]:
            if r["memory_mb"] != 128 or r["version"] != "links" or r["name"] not in demo.CASES:
                continue
            old = by_id[demo.identity(r)]
            self.assertEqual((old["typed"], old["factors"]), (r["typed"], r["factors"]))
            for key in ("events", "edges", "pairs", "rounds", "demand_sha256", "peak_bytes",
                        "contact_index_bytes", "frame_advances"):
                self.assertEqual(old["dispatch"][0][key], r["dispatch"][0][key])
            measured += 1
        self.assertEqual(measured, 136)

    def test_preflight_failure_and_first_pilot_are_preserved(self):
        history = json.loads((ROOT / "pressure/preflight.json").read_text())
        failure = history["rejected_prototype"]
        self.assertIsNone(failure["got"])
        self.assertEqual(failure["expected"], 24_192)
        event = failure["dispatch"]
        self.assertTrue(event["fallback"])
        self.assertEqual((event["contact"], event["reason"], event["events"]), ("refused", "capacity", 131))
        rows = history["pilot"]["rows"]
        self.assertEqual([(r["name"], r["status"]) for r in rows],
                         [(name, "timeout") for name in ("billion-cell", "billion-row") for _ in range(2)])
