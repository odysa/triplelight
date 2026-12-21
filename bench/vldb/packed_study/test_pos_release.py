"""Exercise the published physical and execution evidence in CI."""
from pathlib import Path
import unittest

import pos_release


class Release(unittest.TestCase):
    def test_frozen_replay(self):
        root = Path(__file__).resolve().parents[2] / "results/vldb-pos-order-v1"
        result = pos_release.verify(root)
        self.assertEqual(result["completed"], dict(builds=66, diagnostic=440, http=880, ids=880))
        self.assertEqual(result["optima"], dict(closed_bound=21, matched=24))
        self.assertEqual(result["priced"], dict(independent=9, ordered=9, scatter=6))
        example = result["counterexample"]
        self.assertEqual(example["ratio"], 525160 / 524921)
        self.assertEqual(example["proof"]["fraction"], [523963000, 523724000])
