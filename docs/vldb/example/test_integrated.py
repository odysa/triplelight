"""Acceptance, membership, tape and coverage checks on the tiny native queries."""

import gzip
import json
import unittest

from .integrated import checksum
from .integrated_audit import STORE, replay


class Example(unittest.TestCase):
    def setUp(self):
        raw = (STORE / "commands.json.gz").read_bytes()
        self.assertEqual(checksum(raw), "d17e43177fd926e95cfd2da3dca40e3ee5536f045befb5d2029796bec5d01244")
        self.record = json.loads(gzip.decompress(raw))

    def test_commands(self):
        expected = json.loads((STORE / "summary.json").read_bytes())
        self.assertEqual(replay(self.record), expected)
        self.assertEqual(expected["tiny"]["totals"]["answers"], 48)
        self.assertEqual(expected["threshold"]["totals"]["answers"], 60)

    def test_weights_and_tapes(self):
        row = self.record["tiny"]["builds"]["original-shared"]["queries"]["weighted-packed"]
        row["factors"][0]["source_weights"][0] += 1
        with self.assertRaisesRegex(ValueError, "weights"):
            replay(self.record)
        row["factors"][0]["source_weights"][0] -= 1
        row["events"][0]["events"][0][6] = None
        with self.assertRaisesRegex(ValueError, "events missing"):
            replay(self.record)
        row["paths"][0]["edges"] -= 1
        with self.assertRaisesRegex(ValueError, "neighbor"):
            replay(self.record)

    def test_absent_or_incorrect_decision(self):
        row = self.record["threshold"]["builds"]["aliases-511-ordinary"]["queries"]["weighted-packed"]
        row["decisions"][0]["outcome"] = "Accepted"
        with self.assertRaisesRegex(ValueError, "access choice"):
            replay(self.record)
        row["decisions"][0]["outcome"] = "Declined"
        row["events"][0]["decisions"][0][4] = False
        with self.assertRaisesRegex(ValueError, "explicit decision"):
            replay(self.record)


if __name__ == "__main__":
    unittest.main()
