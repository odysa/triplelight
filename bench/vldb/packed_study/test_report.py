"""Replay both experiments and reject single-field changes to their controls."""
from copy import deepcopy
import gzip
import json
from pathlib import Path
import unittest

from report import check, report

ROOT = Path(__file__).resolve().parents[2] / "results/vldb-packed-campaigns"


class Replays(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.example = json.loads(gzip.decompress((ROOT / "joint.json.gz").read_bytes()))

    def test_historical_attempts_and_paired_calls(self):
        replay = report(ROOT)
        self.assertEqual(replay, json.loads((ROOT / "report.json").read_bytes()))
        panels = [panel for campaign in replay.values() for panel in campaign["panels"].values()]
        self.assertEqual(sum(row["attempts"] for row in panels), 402)
        self.assertEqual(sum(row["query_visits"] for row in panels), 5430)

    def change(self, path, value):
        row = deepcopy(self.example)
        record = row
        for part in path[:-1]:
            record = record[part]
        record[path[-1]] = value
        with self.assertRaises(ValueError):
            check(row, "joint")

    def test_attempt_controls(self):
        root = ("panels", "both-core")
        for key, value in (("boot", "fresh"), ("os_pages", "warm"), ("stats", False),
                           ("manifest_sha256", "0"*64), ("packed_source", "gap")):
            self.change((*root, key), value)
        for key, value in (("success", False), ("turn", 1), ("mode", "owned"), ("arm", "other")):
            self.change((*root, "attempts", 0, key), value)

    def test_answers_and_clocks(self):
        root = ("panels", "both-core", "attempts", 0, "queries", "01-dense")
        for key, value in (("rows_sha256", [0, "0"*64]), ("warmup_ms", []), ("timed_ms", []),
                           ("median_ms", 5000)):
            self.change((*root, key), value)
        self.change((*root, "timed_ms", 0), float("nan"))
        self.change(("panels", "both-core", "reference", "answers", "01-dense"), [0, "0"*64])

    def test_order_streams_and_generation(self):
        prefix = ("stores", "both", "comparison", "comparisons", 0)
        for key, value in (("full", False), ("checked_rows", 1), ("checked_blocks", 1),
                           ("checked_sha256", "0"*64), ("formats", ["RDFIDX05"]*2)):
            self.change((*prefix, key), value)
        self.change((*prefix, "identities", 0), "a"*64)
        self.change(("stores", "both", "files", "pos", "identity"), "1"*64)
        self.change(("usage", "both-ingest", "exit"), 1)
        self.change(("source",), "wrong")
        self.change(("status",), [])


if __name__ == "__main__":
    unittest.main()
