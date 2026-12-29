#!/usr/bin/env python3
"""In-memory challenges, including rehashed mutations below the file checksum layer."""
from collections import Counter
from fractions import Fraction
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import contrasts as c
import evidence as e
import oracle
import replay


class Audit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.index = e.admit()
        cls.refs = oracle.reconstruct(SOURCE, cls.index)
        cls.sessions, cls.stream, cls.markers = e.receipts()
        cls.checked = e.verify(cls.index, cls.refs, cls.sessions, cls.stream, cls.markers)
        cls.checked.update(c.compare(cls.checked))
        cls.checked["references"] = oracle.references(cls.refs)

    def test_transfer(self):
        files = replay.verify_report(self.index, self.checked)
        self.assertEqual(len(files), 14)
        for stem in replay.DISPLAY:
            key = stem + ".tsv"
            self.assertEqual(files[key], (oracle.ROOT / "tables" / key).read_bytes())

    def test_rank_bounds(self):
        self.assertEqual(self.refs["edge-tie"]["interior"], 0)
        self.assertTrue(self.refs["edge-invert"]["hidden_sensitive"])
        self.assertEqual(self.refs["edge-end"]["histograms"], 0)
        self.assertEqual(self.refs["edge-past"]["histograms"], 0)
        self.assertEqual(self.refs["edge-partial"]["rows"], 3)
        self.assertEqual(self.refs["edge-max"]["route"], "rank")
        for label in ("inactive", "zero", "offset"):
            self.assertEqual(self.refs["edge-" + label]["route"], "inactive")
        self.assertEqual(self.refs["edge-capacity"]["route"], "fallback")
        self.assertEqual(self.refs["edge-capacity"]["rows"], 1)
        self.assertEqual(sum(x["rows"] for x in self.checked["diagnostic"]), 107676)
        self.assertEqual(sum(x["body_bytes"] for k in ("diagnostic", "timed")
                             for x in self.checked[k]), 28810872)

    def test_schedule(self):
        for api in e.APIS:
            for lead in e.APIS:
                by_block = {}
                for w in self.checked["workers"]:
                    if w["api"] == api and w["lead"] == lead:
                        by_block.setdefault(w["block"], []).append(w["arm"])
                self.assertEqual(len({tuple(v) for v in by_block.values()}), 6)
        idx = dict(self.index, registered_order_sha256="0"*64)
        with self.assertRaises(AssertionError):
            e.verify(idx, self.refs, self.sessions, self.stream, self.markers)

    def test_session(self):
        for slot, change in [(1, dict(dispatch_ns=1)), (0, dict(remaining_ns=1)),
                             (0, dict(exit=-15)), (3, dict(exit=0)), (6, dict(trace_count=1)),
                             (1, dict(arm="S")), (0, dict(metadata_sha256="1"*64)),
                             (2, dict(disk_ok=False)), (6, dict(stdout_sha256="2"*64))]:
            ws = list(self.sessions)
            ws[slot] = ws[slot] | change
            with self.subTest(slot=slot, delta=change), self.assertRaises(AssertionError):
                e.verify(self.index, self.refs, ws, self.stream, self.markers)

    def test_markers(self):
        lines = self.markers.splitlines(keepends=True)
        lines[1], lines[2] = lines[2], lines[1]
        with self.assertRaises(AssertionError):
            e.verify(self.index, self.refs, self.sessions, self.stream, b"".join(lines))

    def test_rehashed_calls(self):
        for slot, change in [(0, dict(ordinal=1)), (6, dict(rows=31)), (0, dict(size=-1)),
                             (0, dict(key="edge-one")), (0, dict(ns=0)), (0, dict(ns=True)),
                             (0, dict(sha256="a"*64)), (0, dict(drop_ns=-1)), (0, dict(ok=False)),
                             (9, dict(drop_ns=1)), (3, dict(code=503)), (3, dict(media="text/html"))]:
            ws = list(self.sessions)
            start = sum(w["samples"] for w in ws[:slot])
            lines = self.stream.splitlines(keepends=True)
            lines[start] = oracle.pack(json.loads(lines[start]) | change)
            sample = b"".join(lines[start:start + ws[slot]["samples"]])
            ws[slot] = dict(ws[slot], samples_sha256=oracle.digest(sample))
            stream = b"".join(lines)
            idx = dict(self.index, samples_sha256=oracle.digest(stream))
            with self.subTest(slot=slot, delta=change), self.assertRaises(AssertionError):
                e.verify(idx, self.refs, ws, stream, self.markers)

    def test_regressions_retained(self):
        self.assertEqual(Counter(r["pair"] for r in self.checked["losses"]), dict(RA=75, SA=75, SR=534))
        self.assertEqual(Counter(r["pair"] for r in self.checked["block_losses"]), dict(SR=41))
        self.assertTrue(all(r["route"] == "fallback" for r in self.checked["losses"] if r["pair"] != "SR"))
        trimmed = dict(self.checked, losses=self.checked["losses"][1:])
        with self.assertRaises(AssertionError):
            replay.verify_report(self.index, trimmed)
        false_clock = self.checked["timed"][:]
        false_clock[0] = dict(false_clock[0], ns=false_clock[0]["ns"] + 1)
        with self.assertRaises(AssertionError):
            replay.verify_report(self.index, dict(self.checked, timed=false_clock))

    def test_exact_unrounded(self):
        for k in (0, 1, 999999, 1000000, 2345678):
            tie = Fraction(2*k+1, 2_000_000)
            self.assertEqual(c.gm([tie]*12), (k + k % 2)/1e6)
            self.assertEqual(c.gm([tie - Fraction(1, 10**18)]), k/1e6)
            self.assertEqual(c.gm([tie + Fraction(1, 10**18)]), (k+1)/1e6)
        self.assertEqual(c.gm([Fraction(10**15 + 1, 10**15)]), 1.0)
        self.assertEqual(c.distribution(range(1, 13))["p95_ns"], 12)
        self.assertEqual(c.distribution(range(1, 145))["p99_ns"], 143)


if __name__ == "__main__":
    SOURCE = replay.arguments().source
    unittest.main(argv=[sys.argv[0]])
