"""Mutations and independent clock arithmetic for the published release."""
import copy
import gzip
import json
import math
from pathlib import Path
from statistics import median
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import replay

DATA = HERE/"A115"
PIN = "e8255efd90271b798a42fc8e558fc1ff1434e4e71acfa87eee4c97c6cc498539"


class TestReplay(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = json.loads(replay.pinned(DATA/"index.json", PIN))
        cls.panels = json.loads(gzip.decompress((DATA/"panel.json.gz").read_bytes()))

    def test_replay_and_independent_primary(self):
        self.assertEqual(replay.replay(DATA, PIN)[0], [395, 4, 0])
        groups = replay.rows(gzip.decompress((DATA/"groups.tsv.gz").read_bytes()))
        primary = [r for r in groups if r["primary"] == "True" and r["group"] == "all"]
        self.assertEqual(len(primary), 6)
        for p, r in zip(self.panels, primary, strict=True):
            self.assertEqual(p["label"], r["panel"])
            m = {(q, t, arm): ns for t,q,_,arm,_,_,_,ns,_ in p["turns"]}
            ratios = [median(m[q,t,"lift"]/m[q,t,"cross"] for t in range(12)) for q in range(24)]
            self.assertAlmostEqual(float(r["block_ratio"]), math.prod(ratios)**(1/24))
            self.assertEqual(int(r["losses"]), sum(v > 1 for v in ratios))
            self.assertEqual(int(r["wins"]), sum(v < 1 for v in ratios))
            times = [sum(v for (q,t,a),v in m.items() if a == arm) for arm in ("lift","cross")]
            self.assertEqual(times, [int(r["ns"]), int(r["ref_ns"])])
        self.assertEqual([int(r["losses"]) for r in primary], [2,14,22,4,12,16])

    def test_raw_capture_rejects_changes(self):
        fields = [(0,1),(1,1),(2,1),(3,"lift"),(4,1),(5,-1),(5,0),(6,True),(7,0),(8,1)]
        for field, value in fields:
            p = copy.deepcopy(self.panels[0])
            p["turns"][0][field] = value
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                replay.measure(p,self.registry["arms"],0)
        p["turns"].pop()
        with self.assertRaisesRegex(ValueError, "turn count"):
            replay.measure(p,self.registry["arms"],0)

    def test_release_pin(self):
        with self.assertRaisesRegex(ValueError, "pin mismatch"):
            replay.replay(DATA, "0"*64)

    def test_private_fields_and_mirrors(self):
        p = copy.deepcopy(self.panels)
        p[0]["keys"] = [1, 2]
        with tempfile.TemporaryDirectory() as t, self.assertRaisesRegex(ValueError, "process identity"):
            replay.verify_panels(self.registry,p,Path(t))
        req = p[0]["requests"]
        req[1][1] += 1
        with self.assertRaisesRegex(ValueError, "mirrored degree"):
            replay.requests(req, [], "frozen")
        req[1].extend([22, 31])
        with self.assertRaisesRegex(ValueError, "request fields"):
            replay.requests(req, [], "frozen")

    def test_clean_clock_policy(self):
        for scorer in (replay.score115, replay.score116):
            t = {(arm,q,r):(1,2,16) for arm in (0,1) for q in range(2) for r in range(12)}
            t[0,0,1] = (0,2,16)
            t[1,1,8] = (1,0,16)
            score = scorer.comparison(t,0,1,[0,1])
            self.assertIsNone(score["single_ratio"])
            self.assertIsNone(score["pair_ratio"])
            self.assertEqual(score["block_ratio"],1)
            t[0,0,1] = (0,2,0)
            score = scorer.comparison(t,0,1,[0,1])
            self.assertIsNone(score["block_ratio"])
            self.assertIsNone(score["total_ratio"])

    def test_report_replacements(self):
        for altered in (b"n\tratio_f\n2\t1.25\n", b"n\tratio_f\n1\t1.2\n", b"n\tratio_f\n1\t\n"):
            with self.assertRaises(ValueError):
                replay.same_table(b"n\tratio_f\n1\t1.25\n", altered)


if __name__ == "__main__":
    unittest.main()
