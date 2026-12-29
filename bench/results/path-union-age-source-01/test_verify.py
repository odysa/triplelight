"""Offline mutation tests for the sealed age variants and build receipts."""

import argparse
from copy import deepcopy
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import verify


class ReplayTests(unittest.TestCase):
    def test_disjoint_edits(self):
        for arm, paths in verify.EDITS.items():
            self.assertEqual(sorted(p for p in trees[arm] if trees[arm][p] != trees["G"][p]), paths)
        self.assertEqual(trees["E1"][verify.SPARSE], trees["E"][verify.SPARSE])
        self.assertNotEqual(trees["E1"][verify.FRESH], trees["E"][verify.FRESH])

    def test_strict_patch(self):
        for arm, before, after in (("H", b"diff --git a/", b"diff --git a/../"),
                                   ("H", b"@@ -9,6", b"@@ -10,6"),
                                   ("E1", b"+++ b/", b"+++ b/other/"),
                                   ("E", b"100644", b"100755")):
            original = patches["G-to-" + arm]
            changed = original.replace(before, after, 1)
            self.assertNotEqual(original, changed)
            with self.assertRaises(ValueError):
                verify.step(arm, trees["G"], changed, bridge, inputs[3])

    def test_resealed_cutoff(self):
        bad = deepcopy(ident)
        mutation = patches["G-to-H"].replace(b"PREFIX: usize = 8;", b"PREFIX: usize = 9;")
        self.assertNotEqual(mutation, patches["G-to-H"])
        bad["deltas"]["G-to-H"]["sha256"] = verify.digest(mutation)
        with self.assertRaisesRegex(ValueError, "H cumulative source identity"):
            verify.reconstruct(bad, patches | {"G-to-H": mutation}, bridge, inputs)

    def test_pins(self):
        for arm in ("E1", "E", "H"):
            for key in ("patch_sha256", "overlay_sha256", "source_sha256"):
                bad = deepcopy(ident)
                bad["variants"][arm][key] = "0" * 64
                with self.assertRaisesRegex(ValueError, arm + " cumulative source identity"):
                    verify.reconstruct(bad, patches, bridge, inputs)

    def test_failure_preserved(self):
        bad = deepcopy(ident)
        bad["checks"]["E1"]["status"]["deslop"] = 0
        with self.assertRaisesRegex(ValueError, "gate status"):
            verify.audit(bad, receipts, bridge, trees, exported, failure)
        with self.assertRaisesRegex(ValueError, "E1 focused01"):
            verify.audit(ident, receipts, bridge, trees, exported, failure[:-1])
        wrong = exported | {"E1.diff": exported["E.diff"]}
        with self.assertRaisesRegex(ValueError, "E1 intake01"):
            verify.audit(ident, receipts, bridge, trees, wrong, failure)

    def test_registration_swaps(self):
        for key in ("registration_sha256", "captures", "kit", "incremental"):
            bad = deepcopy(ident)
            bad["studies"]["E"][key] = bad["studies"]["H"][key]
            with self.assertRaises(ValueError):
                verify.audit(bad, receipts, bridge, trees, exported, failure)
        bad = deepcopy(ident)
        bad["releases"]["E"]["binaries"] = bad["releases"]["H"]["binaries"]
        with self.assertRaisesRegex(ValueError, "binary pin"):
            verify.audit(bad, receipts, bridge, trees, exported, failure)

    def test_read_only_binaries_and_new_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data = {"G": {"binaries": {}}}
            (root / "G").mkdir()
            for key, name in verify.BINARIES.items():
                (root / "G" / name).write_bytes(key.encode())
                data["G"]["binaries"][key] = verify.digest(key.encode())
            verify.binaries(root, data)
            (root / "G" / "wdbench-ids").write_bytes(b"http")
            with self.assertRaisesRegex(ValueError, "binary"):
                verify.binaries(root, data)
            with self.assertRaises(FileExistsError):
                verify.write(root, exported, inputs[3])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path, default=verify.HERE.parent)
    parser.add_argument("--history", type=Path, help="used only by the main verifier")
    args = parser.parse_args()
    ident, patches, receipts, bridge, inputs = verify.load(args.results)
    trees, exported = verify.reconstruct(ident, patches, bridge, inputs)
    failure = verify.read(verify.HERE / "failure.txt")
    verify.audit(ident, receipts, bridge, trees, exported, failure)
    unittest.main(argv=[sys.argv[0]])
