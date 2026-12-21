"""Mutation checks for the planted and independently referenced panels."""
import json
import unittest

from . import chunk_dispatch, chunk_report
from .chunk_capture import DIRECTORY
from .linked_dispatch import LARGE, REPEAT, read_ledger


class PlantedChunkReplay(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with (DIRECTORY / "runs.jsonl").open() as source:
            cls.header = json.loads(next(source))
            cls.rows = [json.loads(line) for line in source]

    def test_full_panel_reproduces_both_competitive_ratios(self):
        r = chunk_report.verify(self.header, self.rows)
        self.assertEqual((r["attempts"], r["verified"]), (1768, 1768))
        self.assertEqual((r["audit_attempts"], r["diagnostics_per_cell"]), (104, 16))
        self.assertEqual(r["structure"]["full-bound"]["arms"]["priced"]["ratio"], "77/64")
        certified = r["structure"]["certificate-bound"]["arms"]["certified"]
        self.assertEqual(certified["ratio"], "1233/1025")
        self.assertEqual(certified["weight_reads"], 1984)
        self.assertEqual(r["once_per_shape"]["certified"], {
            "marked_labels": 11140, "marked_rows": 18644, "total": 107292,
            "weight_reads": 1989, "weight_chunks": 162,
        })
        for changes in r["diagnostic_changes"].values():
            for change in changes.values():
                self.assertEqual(change["lower"]+change["tied"]+len(change["higher"]), 13)

    def test_invalid_or_partially_renamed_weight_evidence_is_rejected(self):
        i = next(i for i, row in enumerate(self.rows)
                 if row["arm"] == "priced" and row["id"] == "full-bound")
        row = self.rows[i]
        for delta in (dict(weight_labels=True), dict(weight_reads=0), dict(weight_chunks=0),
                      dict(weight_lower_yes=0), dict(sign_prefix_yes=row["weight_lower_yes"]),
                      dict(weight_ns=row["replay_ns"]+1)):
            rows = self.rows.copy()
            rows[i] = row | delta
            with self.assertRaises(ValueError):
                chunk_report.verify(self.header, rows)

    def test_timeout_stays_visible_and_prevents_a_timing_summary(self):
        rows = self.rows.copy()
        rows[-1] = {k: rows[-1][k] for k in
                    ("id", "arm", "block", "status", "start", "peak_reserved_bytes")}
        rows[-1]["status"] = "timeout"
        summary = chunk_report.verify(self.header, rows)
        self.assertEqual(summary["failures"], rows[-1:])
        self.assertNotIn("diagnostic_medians", summary)


class RealChunkReplay(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ledger = read_ledger(DIRECTORY / "wdbench.jsonl")

    def mutated(self, arm, cap, key, change):
        rows = self.ledger["runs"].copy()
        i = next(i for i, row in enumerate(rows)
                 if row["arm"] == arm and row["memory_mib"] == cap and row["id"] == key)
        rows[i] = rows[i] | change(rows[i])
        return self.ledger | {"runs": rows}

    def test_panel_includes_reused_workers_and_pressure_boundaries(self):
        r = chunk_dispatch.verify(self.ledger)
        self.assertEqual((r["attempts"], r["sentinels"]), (100, 14))
        self.assertEqual(r["successful"], 97)
        self.assertEqual(r["failures"], [
            dict(arm=arm, id=LARGE, memory_mib=728, status="timeout") for arm in chunk_dispatch.PRESSURE
        ])
        self.assertEqual(r["cohort"]["retain"]["ok"], 10)
        self.assertEqual(r["cohort"]["certified"]["total"]-r["cohort"]["bitmap"]["total"], 12639)
        self.assertEqual(r["modeled"][REPEAT]["certified"]["weights"], 0)
        for arm in chunk_dispatch.PRESSURE:
            self.assertGreaterEqual(r["pressure"][arm]["refusals"], 1)

    def test_bad_order_peak_or_premature_marking_invalidates_the_ledger(self):
        for args in (("linked", 1024, REPEAT, lambda r: dict(demand_sha256="0"*64)),
                     ("retain", 729, LARGE, lambda r: dict(memory=r["memory"] | {"peak_reserved_bytes": 0})),
                     ("certified", 728, LARGE, lambda r: dict(replay={"marked_rows": 0})),
                     ("priced", 1024, REPEAT, lambda r: dict(replay=r["replay"] | {"weight_reads": 900}))):
            with self.assertRaises(ValueError):
                chunk_dispatch.verify(self.mutated(*args))
