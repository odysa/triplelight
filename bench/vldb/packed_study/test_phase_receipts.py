"""Heap charges on the frozen worker, including adverse scopes and unchanged replay peaks."""
import json
from hashlib import sha256
import unittest

from phase_replay import ARCHIVE, MODES, REGRESSION, load, summarize


class Scopes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = load(ARCHIVE)
        cls.report = summarize(cls.data)

    def test_frozen_receipt(self):
        self.assertEqual(self.data["revision"], "d524cce5e2457a603c08d926d5c7f35e12333723")
        self.assertEqual(self.data["worker"],
                         "55604da6de0a72f3a92c847fd02d4727c064dbcd3e34761880aab295a73661df")
        self.assertEqual(sha256(ARCHIVE.read_bytes()).hexdigest(),
                         "870c5dac51a99ce30313e8d85e53c64a3e245e6e06d95c5487256408c772ed22")
        raw = (json.dumps(self.report, sort_keys=True, indent=2) + "\n").encode()
        self.assertEqual(sha256(raw).hexdigest(),
                         "0a6f4b14f6f9f6e829cc3367efb1c3699e59e78c85e6709dbdd145e7c4135bb6")

    def test_all_allocations_explained(self):
        for space, row in self.data["rows"]:
            retained = row["slot"] if not row["phase"] else 0
            decoder = row["plain"] * 97 * 24
            self.assertEqual(space["live"], retained)
            self.assertEqual(space["heap_volume"], space["volume"] + retained + decoder)
            self.assertEqual(space["heap_peak"], space["maximum"] + retained + decoder)
        self.assertEqual(self.report["all"]["residual_live"], 0)

    def test_replay_eliminates_the_maximum_saving(self):
        for arm in MODES:
            rows = [(s, r) for s, r in self.data["rows"]
                    if r["arm"] == arm and r["case"] not in REGRESSION]
            opening = max(s["heap_peak"] for s, r in rows if not r["phase"])
            later = max(s["heap_peak"] + r["slot"] for s, r in rows if r["phase"])
            self.assertEqual(opening, 271832 if arm in ("copy", "vector") else 172673)
            self.assertEqual(later, 271832)

    def test_volume_regressions_remain_visible(self):
        comparison = self.report["registered_forward_aligned_acquire"]
        self.assertEqual([comparison[k] for k in ("heap_peak_lower", "heap_peak_same", "heap_peak_higher")],
                         [2, 40, 6])
        for mode in ("forward", "aligned"):
            adverse = self.report["adversarial_" + mode + "_acquire"]
            self.assertEqual((adverse["allocations"], adverse["heap_volume"], adverse["heap_peak"]),
                             (5, 41733, 17652))
