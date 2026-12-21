"""Check archived supplemental controls, including an aborted second cursor start."""

import gzip
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from .role_alias_physical import RECEIPTS, verify


class PhysicalReturns(unittest.TestCase):
    def test_complete(self):
        result = verify(RECEIPTS)
        self.assertEqual(sum(c["correct"] for c in result.values()), 672)
        self.assertEqual(sum(c["refused"] for c in result.values()), 672)
        self.assertEqual(result["dead"]["refused_before_reverse"], 168)
        for name in ("incoming", "outgoing"):
            self.assertEqual(result[name]["predicted_alias_returns"], 70)

    def test_identity_and_refusal(self):
        with gzip.open(RECEIPTS) as source:
            original = source.readlines()
        for slot, key, changed in [(3, "mass", "35"), (4, "mass", "0")]:
            with self.subTest(slot=slot), TemporaryDirectory() as tmp:
                archive = Path(tmp) / "edited.json.gz"
                rows = original.copy()
                invocation = json.loads(rows[slot])
                data = json.loads(invocation["result"]["stdout"])
                data[key] = changed
                invocation["result"]["stdout"] = json.dumps(data)
                rows[slot] = (json.dumps(invocation) + "\n").encode()
                with gzip.open(archive, "wb") as dest:
                    dest.writelines(rows)
                with self.assertRaises(ValueError):
                    verify(archive)


if __name__ == "__main__":
    unittest.main()
