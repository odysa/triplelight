"""Pin exact one-batch receipts independently of the replay host's allocator and page size."""
from hashlib import sha256
from pathlib import Path
import unittest

import batch_verify as audit


EVIDENCE = Path(__file__).resolve().parents[2] / "results/vldb-packed-batch/observations.json.gz"


class Receipt(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.study = audit.read(EVIDENCE)
        cls.result = audit.report(cls.study)

    def test_seals(self):
        self.assertEqual(sha256(EVIDENCE.read_bytes()).hexdigest(),
                         "5ff33304b44c88f0a16c7d9399196716bc323f593e176eadc048b55426b943dc")
        self.assertEqual(self.study["setup"]["worker"], dict(
            revision="f2e3c5ce6d86bb5426f2d259536213dbeadf9800",
            sha256="6fde38d20b67cbeb0161904f82c5e846b5648809924b3298be151b476be3bc84"))
        self.assertEqual(audit.digest(self.result),
                         "833007a03560442d24b72bc5a95f33f2608396a4f984a2c2a86d68365b381d23")
        self.assertEqual(self.study["complete"]["outcomes"], {"ok": 128})
        self.assertEqual(self.result["failures"], [])

    def test_matching_controls(self):
        totals = self.result["totals"]
        measured = (("count", 0, 0), ("stream", 7595, 0), ("collect", 7595, 99072))
        for phase, callbacks, output in measured:
            group = totals[f"64-{phase}-both"]
            self.assertEqual((group["pairs"], group["prepaid_down"], group["peak_down"]), (28, 24, 24))
            self.assertEqual((group["before_prepaid"], group["after_prepaid"]), (4130341, 3173197))
            self.assertEqual((group["before_payload"], group["after_payload"]), (900993, 898293))
            for arm in ("before", "after"):
                self.assertEqual(group[arm + "_callbacks"], callbacks)
                self.assertEqual(group[arm + "_output"], output)
                self.assertEqual(group[arm + "_final"], 0)
        stream = totals["64-stream-both"]
        self.assertEqual((stream["before_peak"], stream["after_peak"]), (2682429, 2214781))
        self.assertEqual((stream["before_allocated"], stream["after_allocated"]), (3334707, 2761457))
        self.assertEqual((stream["before_callback"], stream["after_callback"]), (1519580, 1179972))

    def test_non_improvements(self):
        totals = self.result["totals"]
        extra = totals["11-stream-additional"]
        self.assertEqual((extra["pairs"], extra["peak_up"], extra["after_callbacks"]), (9, 9, 1405))
        self.assertEqual((extra["before_payload"], extra["after_payload"]), (0, 121169))
        self.assertEqual(totals["11-stream-neither"]["pairs"], 23)
        self.assertEqual(totals["64-warm-both"]["allocated_up"], 4)
        self.assertEqual(totals["11-warm-neither"]["allocated_up"], 19)
        self.assertTrue(all(v[4] != "lost" for v in self.result["changes"]))

    def test_seam_costs(self):
        saved = {(n, case): -delta["payload"] for cache, n, case, phase, kind, delta in self.result["changes"]
                 if cache == 64 and phase == "stream" and kind == "both" and "payload" in delta}
        self.assertEqual(saved, {(1024, "first"): 1051, (1024, "all"): 283,
                                 (1024, "three"): 1051, (1024, "empty"): 315})
