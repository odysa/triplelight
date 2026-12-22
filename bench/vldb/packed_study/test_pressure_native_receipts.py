"""Verify the native peak, exact digest set, fallbacks and conflicting objectives."""
from hashlib import sha256
import json
import unittest

from pressure_native import ARMS, FILE, load, summarize


class NativeSequences(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.archive = load(FILE)
        cls.report = summarize(cls.archive)

    def test_frozen_output(self):
        self.assertEqual(self.archive["revision"], "8f440dd788dd5f2a208a3fb00b0d610eca5672b4")
        self.assertEqual(self.archive["worker"],
                         "7ff271fcd2b57e0ef3d4e72acf90a3e695b4f7607dddd58eb441ef3246ae7b72")
        self.assertEqual(sha256(FILE.read_bytes()).hexdigest(),
                         "a275ad4e1fab557b3a4f337db254ed383a2a582a8a4da9b60c9ffd602b73a851")
        raw = (json.dumps(self.report, sort_keys=True, indent=2) + "\n").encode()
        self.assertEqual(sha256(raw).hexdigest(),
                         "60961ed7ccad6631677f51969dc5dfe65c74ce36d725fea4e4597cf760c03118")

    def test_every_ordinary_sequence_keeps_the_same_transfer(self):
        for arm in ARMS:
            row = self.report["ordinary_" + arm]
            self.assertEqual((row["transferred"], row["requested"], row["reused"]),
                             (14010522, 14010522, 8832678))
            self.assertEqual((row["copied"], row["residual_live"], row["refused"]), (0, 0, 0))
            self.assertEqual(row["better"], 0 if arm == "forward" else 48)
            self.assertEqual(row["max"], 271832 if arm == "forward" else 172673)
            self.assertEqual(row["groups"], 1070 if arm == "extra" else 1028)
        for _, space, work in self.archive["rows"]:
            self.assertEqual((work["shorts"], work["interrupts"], work["fallback"]), (0, 0, 0))
            self.assertEqual(space["live"], 0 if work["phase"] else work["slot"])

    def test_keep_regressions_and_recoveries(self):
        higher = {}
        for _, space, work in self.archive["rows"]:
            if not work["phase"] and work["arm"] in ("both", "forward"):
                key = work["case"], work["cap"]
                higher.setdefault(key, {})[work["arm"]] = space["peak"]
        losses = {key: v["both"] - v["forward"] for key, v in higher.items()
                  if v["both"] > v["forward"]}
        self.assertEqual(losses, {("prefix", 6171): 224, ("prefix", 131072): 39298,
                                  ("center", 6171): 128, ("straddle", 6171): 128})
        for arm in ARMS:
            row = self.report["adversarial_" + arm]
            self.assertEqual(row["refused"], 2 if arm in ("memory", "both") else 0)
            self.assertEqual(row["max"], 8420 if arm == "extra" else 8826)
        self.assertEqual(self.report["ordinary_memory"]["descriptors"], 107)
        self.assertEqual(self.report["ordinary_both"]["descriptors"], 84)
