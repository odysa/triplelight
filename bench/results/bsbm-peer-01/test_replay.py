#!/usr/bin/env python3
"""Small mutation checks using only the released numerical observation files."""
from pathlib import Path
from xml.etree import ElementTree
import sys
import unittest

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import replay
from replay import d, metrics


class Projection:
    def setUp(self):
        self.head, self.rows = d.read_inputs(self.root)
        self.http = self.head["interface"] == "HTTP"

    def rejects(self):
        with self.assertRaises(ValueError):
            metrics.tables(self.head, self.rows)

    def test_exact_replay(self):
        pin = replay.fingerprint(self.root)
        report = replay.check(self.root, pin)
        self.assertEqual(report["panels"][d.EXPLORE]["attempts"], 480)
        if self.http:
            self.assertEqual(report["panels"][d.EXPLORE]["matches"], 480)
            self.assertEqual(report["panels"][d.SHAPE]["attempts"], 72)
            self.assertEqual(report["panels"][d.SHAPE]["matches"], 60)
        else:
            self.assertEqual(set(report["panels"]), {d.EXPLORE})
        with self.assertRaises(ValueError):
            replay.check(self.root, pin[::-1] + "x")
        for name in ("repeats.svg", "latency.svg", "resources.svg"):
            parsed = ElementTree.fromstring(d.read_bytes(self.root / name))
            self.assertTrue(parsed.tag.endswith("}svg"))
            for element in parsed.iter():
                self.assertNotIn(element.tag.split("}")[-1], ("script", "image", "use", "foreignObject"))

    def test_drop_last(self):
        self.rows.pop()
        self.rejects()

    def test_exchange_two_starts(self):
        self.head["runs"][0], self.head["runs"][2] = self.head["runs"][2], self.head["runs"][0]
        self.rejects()

    def test_segment_order(self):
        self.rows[4], self.rows[5] = self.rows[5], self.rows[4]
        self.rejects()

    def test_reassign_ordinal(self):
        self.rows[60]["pass"] = 1
        self.rejects()

    def test_lost_count(self):
        self.head["runs"][1]["probes"].clear()
        self.rejects()

    def test_bad_timer(self):
        self.head["runs"][0]["session_ns"] = 1
        self.rejects()

    def test_foreign_metadata(self):
        self.rows[0]["extra"] = ""
        self.rejects()

    def test_invalid_integer(self):
        self.head["runs"][0]["stages"][0]["cpu_us"] = True
        self.rejects()

    def test_outcome_labels(self):
        if self.http:
            # All 12 wrong results remain visible with clocks but never yield a ratio.
            pairs, phases, _ = metrics.tables(self.head, self.rows)
            denied = [r for r in pairs if not r["strict_label"]]
            self.assertEqual([(r["label"], r["pair"]) for r in denied], [("Q3", 1), ("Q3", 2)])
            self.assertTrue(all(r["ox_over_tl"] is None and r["tl_warm_ns"] is None for r in denied))
            wrong = [c for c in self.rows if c["status"] == "wrong"]
            self.assertEqual(len(wrong), 12)
            elapsed = next(r for r in phases if r["phase"] == "all" and r["cohort"] == "all_labels"
                           and r["suite"] == d.SHAPE and r["engine"] == d.OX)
            self.assertEqual(sum(c["elapsed_ns"] for c in wrong),
                             elapsed["elapsed_sum_ns"] - elapsed["matched_sum_ns"])
            wrong[0]["status"] = d.GOOD
        else:
            self.rows[0]["status"] = "unknown"
        self.rejects()

    def test_interface_separation(self):
        if self.http:
            self.rows[0]["drop_ns"] = 0
        else:
            self.rows[0]["response_bytes"] = 20
        self.rejects()

    def test_nearest_ranks_and_ties(self):
        self.assertEqual(metrics.nearest([7, 2, 5, 1], 50), 2)
        self.assertEqual(metrics.nearest([0, 0], 99), 0)
        self.assertIsNone(metrics.nearest([], 95))

    def test_repetition_and_zero_clocks(self):
        if self.http:
            pairs, _, _ = metrics.tables(self.head, self.rows)
            group = [p for p in pairs if p["suite"] == d.EXPLORE]
            self.assertEqual(sum(r["first_ox_over_tl"] < 1 for r in group), 27)
            self.assertEqual(sum(r["ox_over_tl"] > 1 for r in group), 40)
            self.assertEqual(sum(r["sum_6_ox_over_tl"] < 1 for r in group), 15)
        else:
            if self.rows[0]["elapsed_ns"] is not None:
                self.rows[0]["elapsed_ns"] = 0
                pairs, _, _ = metrics.tables(self.head, self.rows)
                self.assertIsNone(pairs[0]["first_ox_over_tl"])
            else:
                self.rows[0]["elapsed_ns"] = 0
                self.rejects()


class Embedded(Projection, unittest.TestCase):
    root = ROOT / "owned"


class Server(Projection, unittest.TestCase):
    root = ROOT / "http"


if __name__ == "__main__":
    unittest.main()
