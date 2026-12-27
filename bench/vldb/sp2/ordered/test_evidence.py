"""Reconcile the pinned release and test a whole-process failure without launching a worker."""

import collections
from copy import deepcopy
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import evidence as e
import replay
from test_replay import frame


class Evidence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.index, cls.tables = e.checked()

    def test_roster(self):
        processes = self.tables["process"]
        slots = self.tables["service"]
        self.assertEqual(sum(row["processes"] for row in processes), 524)
        self.assertEqual(sum(row["ok"] for row in processes), 524)
        self.assertEqual(sum(row["issued"] for row in slots), 4192)
        self.assertEqual(sum(row["ok"] for row in slots), 4192)
        self.assertEqual(sum(row["ok"] for row in slots if row["arm"] == "oxigraph"), 64)
        self.assertEqual(
            [len(self.tables[name]) for name in ("process", "service", "paired", "tails")],
            [86, 172, 348, 1392],
        )

    def test_compared_slots(self):
        losses = collections.Counter()
        for row in e.details(self.index, self.tables, True):
            self.assertGreater(row["loss_ns"], 0)
            losses[tuple(row[k] for k in ("study", "scale", "mode", "sweep", "base", "arm"))] += 1
        for row in e.comparisons(self.tables):
            key = tuple(row[k] for k in ("study", "scale", "mode", "sweep", "base", "arm"))
            self.assertEqual(losses[key], row["slower_slots"])
        self.assertEqual(sum(losses.values()), 3153)

    def test_outlier_sensitivity(self):
        blocks = list(e.details(self.index, self.tables, False))
        self.assertEqual(len(blocks), 2256)
        example = [
            row
            for row in blocks
            if row["study"] == "paired"
            and row["mode"] == "http"
            and row["base"] == "fixed"
            and row["arm"] == "off"
            and row["scale"] == 1000000
            and row["sweep"] == "repeat"
            and row["block"] == 0
        ]
        self.assertEqual(len(example), 1)
        self.assertLess(example[0]["block_ratio"], 1)
        self.assertEqual(example[0]["without_block"], 1.006216)

    def test_whole_process_timeout(self):
        jobs = list(replay.jobs("paired", 100000))
        frames = [frame(j) for j in jobs]
        victim = frames[0]
        victim["label"] = "timeout"
        victim["rss_bytes"] = None
        for slot in victim["calls"]:
            slot.update(
                status="timeout",
                correct=None,
                ns=None,
                bytes=None,
                rows=None,
                body=None,
                code=None,
                drop=None,
            )
        replay.check_frame(victim, jobs[0], {}, {})
        rows = list(replay.summarize("paired", 100000, frames))
        affected = [v for kind, v in rows if kind == "service" and v["timeout"]]
        self.assertEqual(len(affected), 2)
        for row in affected:
            self.assertEqual(
                (row["assigned"], row["issued"], row["timeout"], row["ok"]), (16, None, 4, 12)
            )
        wrong = deepcopy(victim)
        wrong["label"] = "ok"
        with self.assertRaisesRegex(ValueError, "process"):
            replay.check_frame(wrong, jobs[0], {}, {})


if __name__ == "__main__":
    unittest.main()
