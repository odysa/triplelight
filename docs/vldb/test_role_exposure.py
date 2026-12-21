"""Check the exposure formulas and source-independent physical witnesses."""

from copy import deepcopy
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest

from bench.vldb.crj.oracle.cut import Certificate
from .role_arrays import ROW
from .role_exposure import run
from .role_native_v2 import PREDICTIONS, envelope, verify_exposure
from .role_prices import digest


class WitnessTests(unittest.TestCase):
    def test_native_summaries(self):
        raw = PREDICTIONS.read_bytes()
        self.assertEqual(verify_exposure(json.loads(raw)), 114)
        data = json.loads(PREDICTIONS.with_name("native-v2.json").read_bytes())
        self.assertEqual(data["exposure_sha256"], digest(raw))
        totals = data["summary"].values()
        self.assertEqual(sum(x["attempts"] for x in totals), 1068)
        self.assertEqual(sum(x["completed"] for x in totals), 1056)
        self.assertEqual(sum(x["budget"] for x in totals), 12)
        self.assertEqual(sum(x["traces"] for x in totals), 176)
        self.assertEqual(sum(x["larger_peak"] for x in totals), 44)
        self.assertEqual(sum(x["more_pending"] for x in totals), 16)
        self.assertEqual(sum(x["transient_peak"] for x in totals), 20)

    def test_lost_lookahead_is_detected(self):
        data = json.loads(PREDICTIONS.read_bytes())["panels"]
        trace = data["compact-subClassOf"]["joint"]["policies"]["Meeting"]
        self.assertEqual(envelope(trace)["extra_pending"], 1)
        bad = deepcopy(trace)
        bad["Stream"]["pending"] -= 1
        with self.assertRaises(ValueError):
            envelope(bad)
        transient = data["expanded-label"]["role"]["policies"]["Forward"]
        self.assertEqual(envelope(transient)["transient_peak"], 1)
        self.assertEqual(transient["max_gap"], 0)


class ExposureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.exe = Path(folder.name) / "audit"
        src = Path(__file__).with_name("role_exposure.rs")
        subprocess.run(["rustc", "--edition=2021", "-O", "-D", "warnings", str(src),
                        "-o", str(cls.exe)], check=True)

    def _check(self, count, miss):
        seed = 2 * count + 1
        goal = seed + count + 1 if miss else count
        rows = [(seed, 0, x) for x in range(1, seed)]
        rows.extend((seed + i, 1, x) for i in range(1, count + 1) for x in (i, count + i))
        if miss:
            rows.append((goal, 0, goal))
        path = self.exe.with_name("test.bin")
        path.write_bytes(b"".join(ROW.pack(*row) for row in rows))
        ref = dict(predicate=0, left=[[seed, 1]] * 17, right=[[goal, 1]] * 17)
        forward = count + int(miss)
        cuts = {"direct": {(0, 0): Certificate.witnesses(forward, 1)}}
        for joint in (False, True):
            costs = run(self.exe, path, ref, cuts, joint, ["Forward"])["policies"]["Forward"]
            m, s = costs["Marks"], costs["Stream"]
            self.assertEqual(costs["forward"], forward)
            self.assertEqual(costs["positions"], count)
            self.assertEqual(costs["intervals"], 1)
            self.assertEqual(costs["seek_calls"], forward)
            self.assertEqual(m["peak_records"], 7 + count)
            self.assertEqual(m["alias_reads"], 0)
            self.assertEqual(s["peak_records"], 8 + count if miss else 6 + 2 * count)
            self.assertEqual(s["pending"], 0 if miss else count - 1)
            self.assertEqual(s["suppressed"], int(miss))
            self.assertEqual(s["peak_records"] - s["visible_peak"], int(miss))
            envelope(costs)

    def test_only_exposure_costs_an_entry(self):
        self._check(1, True)

    def test_no_suppressions_can_still_cost_many_reads(self):
        for d in (2, 8, 256):
            self._check(d, False)


if __name__ == "__main__":
    unittest.main()
