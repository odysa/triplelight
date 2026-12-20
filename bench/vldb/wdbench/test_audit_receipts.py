"""Recompute the published Wave 68 overlap and baseline coverage offline."""
import hashlib
from itertools import combinations_with_replacement
from pathlib import Path
import unittest

import audit
from audit_pack import ordered, parse, validate


ROOT = Path(__file__).resolve().parents[2] / "results/vldb-wave68"


def read(name):
    return parse((ROOT / name).read_bytes())


class AuditReceipts(unittest.TestCase):
    def test_checksums(self):
        files = {}
        for path in sorted(ROOT.rglob("*.json")):
            files[str(path.relative_to(ROOT))] = hashlib.sha256(path.read_bytes()).hexdigest()
        self.assertEqual(len(files), 10)
        self.assertEqual("".join(f"{v}  {k}\n" for k, v in files.items()), (ROOT / "SHA256SUMS").read_text())

    def test_all_gate_pairs(self):
        scope = read("scope.json")
        names = ["original", "derived", "wdphase", "wdoptional", "wdsafe", "wdguard", "allqueries", "sweep"]
        packs = {key: read(f"gate/{key}.json") for key in names}
        pairs = 0
        for a, b in combinations_with_replacement(names, 2):
            if a == b and a in ("original", "derived"):
                continue
            result = audit.compare(packs[a], packs[b], scope)
            self.assertEqual(result["cross_graph"], "original" in (a, b))
            self.assertFalse(result["gate_overlap_only"])
            for modes, groups in result["pairs"].items():
                with self.subTest(left=a, right=b, modes=modes):
                    self.assertEqual(groups["all"]["counts"], dict(
                        match=13, mismatch=0, match_rows=65701, match_empty=3,
                        left_only=0, right_only=0, neither=17))
                    pairs += 1
        self.assertEqual(pairs, 91)

    def test_baseline(self):
        pack = read("full/wdoptional-ids.json")
        validate(pack)
        scope = audit.dimensions(read("scope.json"))
        groups = audit.groups([c.key for c in ordered("full")], scope)
        rows = pack["modes"]["ids"]["outcomes"]
        expected = {"all": (2658, 1142, 7262100, 104), "mapping_insensitive": (2573, 1109, 7235611, 103),
                    "mapping_unknown": (85, 33, 26489, 1)}
        for group, values in expected.items():
            totals = audit.coverage(rows, groups[group])
            self.assertEqual(tuple(totals[k] for k in ("selected", "complete", "rows", "empty")), values)
        overlap = audit.compare(pack, read("gate/wdoptional.json"), scope)
        self.assertTrue(overlap["gate_overlap_only"] and overlap["same_budget"])
        self.assertEqual(overlap["left"]["workers_sha256"]["ids"], overlap["right"]["workers_sha256"]["ids"])
        self.assertEqual(overlap["pairs"]["ids/ids"]["all"]["counts"]["match"], 13)


if __name__ == "__main__":
    unittest.main()
