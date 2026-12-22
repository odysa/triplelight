"""Frozen alternatives, refusals and the unchanged minimum heap from mandatory replay."""
from hashlib import sha256
import json
import unittest

from pressure_replay import FILE, load, replay


class Transfer(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = load(FILE)
        cls.report = replay(cls.data)

    def test_integrity(self):
        self.assertEqual(sha256(FILE.read_bytes()).hexdigest(),
                         "ae305420dea3f2444c1ee90e855f1c9f5a67df3e890c7a0d21b65987fc0a0e0f")
        raw = (json.dumps(self.report, sort_keys=True, indent=2) + "\n").encode()
        self.assertEqual(sha256(raw).hexdigest(),
                         "82bdc15cd96617c65db811366a586a1af9906a732045104752a8edec6e61ad0c")

    def test_fixed_peak_witness(self):
        row, = [r for r in self.data["rows"] if r["case"] == "first" and r["cap"] == 262144]
        (initial, shrink, exact, calls, probes), decoder = row["again"][0]
        self.assertEqual((initial, shrink, exact, calls), (170345, 170062, 170062, 1))
        self.assertEqual(170062 + row["slot"] + decoder, 172673)
        ordinary = self.report["ordinary"]
        self.assertEqual(ordinary["extra_max"], 172673)
        self.assertEqual(ordinary["forward_max"], 271832)
        self.assertEqual(ordinary["both_better"], 48)

    def test_two_refusals_and_counterexamples(self):
        adverse = self.report["adversarial"]
        for objective in ("both", "memory"):
            self.assertEqual(adverse[objective + "_refused"], 2)
            self.assertEqual(adverse[objective + "_excess"], 96)
        self.assertEqual(adverse["extra_refused"], 0)
        ordinary = self.report["ordinary"]
        self.assertEqual(ordinary["both_more_scratch"], 4)
        self.assertEqual(ordinary["memory_more_descriptors"], 10)
        self.assertEqual(ordinary["replay_exact_wins"], 39)
