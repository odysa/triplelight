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
import explore
import replay


class Audit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.index = e.admit()
        cls.refs, cls.responses = oracle.reconstruct(SOURCE, cls.index)
        cls.sessions, cls.stream, cls.markers = e.receipts()
        cls.checked = e.verify(cls.index, cls.refs, cls.sessions, cls.stream, cls.markers)
        cls.checked.update(c.compare(cls.checked))
        cls.checked["references"] = oracle.references(cls.refs, cls.responses)
        cls.checked["matrix"] = list(explore.matrix(cls.checked))
        cls.checked["history"] = list(explore.history(cls.checked["matrix"]))
        cls.checked["sensitivity"] = list(explore.sensitivity(cls.checked))

    def test_transfer(self):
        files = replay.verify_report(self.index, self.checked)
        self.assertEqual(len(files), 18)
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
        self.assertEqual(self.refs["edge-capacity"]["route"], "recover")
        self.assertEqual(self.refs["edge-capacity"]["rows"], 1)
        self.assertEqual(sum(x["rows"] for x in self.checked["diagnostic"]), 238800)
        self.assertEqual(sum(x["body_bytes"] for k in ("diagnostic", "timed")
                             for x in self.checked[k]), 97305408)

    def test_schedule(self):
        permutations = set()
        for api in e.APIS:
            adjacencies, positions = Counter(), Counter()
            for lead in e.APIS:
                by_block = {}
                for w in self.checked["workers"]:
                    if w["api"] == api and w["lead"] == lead:
                        by_block.setdefault(w["block"], []).append(w["arm"])
                self.assertEqual(len({tuple(v) for v in by_block.values()}), 6)
                for seq in by_block.values():
                    permutations.add(tuple(seq))
                    positions.update(enumerate(seq))
                    adjacencies.update(zip(seq, seq[1:]))
            self.assertEqual(len(positions), 16)
            self.assertEqual(len(adjacencies), 12)
            self.assertEqual(set(positions.values()) | set(adjacencies.values()), {3})
        self.assertEqual(len(permutations), 24)
        idx = dict(self.index, registered_order_sha256="0"*64)
        with self.assertRaises(AssertionError):
            e.verify(idx, self.refs, self.sessions, self.stream, self.markers)

    def test_session(self):
        for slot, change in [(1, dict(dispatch_ns=1)), (0, dict(remaining_ns=1)),
                             (0, dict(exit=-15)), (4, dict(exit=0)), (8, dict(trace_count=1)),
                             (1, dict(arm="S")), (0, dict(metadata_sha256="1"*64)),
                             (2, dict(disk_ok=False)), (8, dict(stdout_sha256="2"*64))]:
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
        for slot, change in [(0, dict(ordinal=1)), (8, dict(rows=31)), (0, dict(size=-1)),
                             (0, dict(key="edge-one")), (0, dict(ns=0)), (0, dict(ns=True)),
                             (0, dict(sha256="a"*64)), (0, dict(drop_ns=-1)), (0, dict(ok=False)),
                             (12, dict(drop_ns=1)), (4, dict(code=503)), (4, dict(media="text/html"))]:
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
        self.assertEqual(Counter(r["pair"] for r in self.checked["losses"]), dict(CR=164, RA=769, SR=145, SC=1120))
        self.assertEqual(Counter(r["pair"] for r in self.checked["block_losses"]), dict(RA=68, SC=89))
        self.assertTrue(all(r["control_route"] == "rank" for r in self.checked["losses"] if r["pair"] in ("CR", "SR")))
        trimmed = dict(self.checked, losses=self.checked["losses"][1:])
        with self.assertRaises(AssertionError):
            replay.verify_report(self.index, trimmed)
        false_clock = self.checked["timed"][:]
        false_clock[0] = dict(false_clock[0], ns=false_clock[0]["ns"] + 1)
        with self.assertRaises(AssertionError):
            replay.verify_report(self.index, dict(self.checked, timed=false_clock))

    def test_jena(self):
        status = (oracle.ROOT / "arq/status.tsv").read_bytes()
        key = "probe-ninth"
        bad = self.responses | {key: (0, "0"*64)}
        with self.assertRaises(AssertionError):
            oracle.arq_checks(self.index, self.refs, bad, status)
        with self.assertRaises(AssertionError):
            oracle.arq_checks(self.index, self.refs, self.responses, status.replace(b"ok", b"bad", 1))
        old = self.refs | {"stress-strideok": self.refs["cross-strideok"]}
        with self.assertRaises(AssertionError):
            oracle.references(old, self.responses)

    def test_wide_fallback(self):
        self.assertEqual(self.refs["probe-ninth"]["markers"], ["PAGE336 fallback"])
        self.assertEqual(self.refs["probe-tiewide"]["interior"], 0)
        self.assertEqual(len(self.checked["matrix"]), 2576)
        for r in self.checked["matrix"]:
            if r["key"] == "probe-ninth":
                self.assertEqual({r[k + "_predicted_action"] for k in "RCS"}, {"fallback"})
            if r["key"].startswith(("fresh-", "cross-")):
                self.assertEqual(r["R_predicted_action"], "fallback")
                self.assertEqual({r[k + "_predicted_action"] for k in "CS"}, {"recover"})
        amended = self.markers.replace(b"PAGE339 recover", b"PAGE336 fallback", 1)
        with self.assertRaises(AssertionError):
            e.verify(self.index, self.refs, self.sessions, self.stream, amended)

    def test_decision(self):
        decision = c.decision(self.checked)
        self.assertTrue(decision["meets_directional_target"])
        self.assertEqual(len(decision["unchanged_flags"]), 4)
        self.assertEqual(decision["sham_flags"], [])
        self.assertEqual(decision["pooled_p99_flags"], [["http", 0, "fresh", "SC", 1.189555]])
        for pair, field, value in (("CR", "gm", 0.90), ("SR", "gm", 1.0), ("CR", "later", 1.0),
                                   ("CR", "omit_mirror_max", 1.0), ("CR", "reverse", 1.0)):
            rows = [r | {field: value} if r["pair"] == pair and r["section"] == "fresh" else r
                    for r in self.checked["ratios"]]
            self.assertFalse(c.decision(self.checked | {"ratios": rows})["meets_directional_target"])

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
