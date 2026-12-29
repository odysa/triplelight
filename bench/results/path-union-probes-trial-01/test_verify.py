"""Reject driver mixing, drift in source repairs and substituted builds."""

import argparse
from copy import deepcopy
from pathlib import Path
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import restore
import source


class EvidenceTests(unittest.TestCase):
    def test_fixtures_unchanged(self):
        for pair, files in kits.items():
            for name in ("nested.py", "adversary.py", "suite.py", "E.sha256",
                         "support/framed.py", "support/worker.py"):
                self.assertEqual(files[name], before[name])
            self.assertNotEqual(files["predictions.json"], before["predictions.json"])
            for arm in pair:
                self.assertEqual(files[arm + ".sha256"], exports[arm + ".sha256"])

    def test_resealed_driver(self):
        altered = deepcopy(spans["EM"])
        altered["binding.py"][0][3] += "\n"
        with self.assertRaises(ValueError):
            restore.apply("EM", before, altered)
        with self.assertRaises(ValueError):
            restore.apply("EJ", before, spans["EM"])
        with self.assertRaises(ValueError):
            restore.apply("EJ", before, spans["EJ"] | {"../out": []})
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(FileExistsError):
                restore.restore(results, Path(tmp))

    def test_attempts_separate(self):
        self.assertEqual(trees["J"][source.MODULE + ".rs"], trees["E"][source.MODULE + ".rs"])
        self.assertEqual(len({tree[source.SPARSE] for tree in trees.values()}), 5)
        for arm in ("M1", "M2"):
            self.assertNotIn(arm, meta["releases"])
            bad = deepcopy(meta)
            bad["variants"]["M"] = bad["variants"][arm]
            with self.assertRaisesRegex(ValueError, "M source identity"):
                source.recover(bad, patches, context)
        for arm, name in (("M1", "clippy"), ("M2", "deslop")):
            bad = deepcopy(meta)
            bad["checks"][arm]["gate"][name] = 0
            with self.assertRaisesRegex(ValueError, "gate status"):
                source.audit(bad, receipts, exports)

    def test_context_and_repair(self):
        for key, old, new in (("M1-to-M2", b"@@ -493,", b"@@ -492,"),
                              ("M2-to-M", b" 100644", b" 100755"),
                              ("E-to-J", b"--- a/", b"--- a/../")):
            changed = patches[key].replace(old, new, 1)
            self.assertNotEqual(changed, patches[key])
            bad = deepcopy(meta)
            bad["patches"][key] = restore.digest(changed)
            with self.assertRaises(ValueError):
                source.recover(bad, patches | {key: changed}, context)

    def test_binary_pins(self):
        bad = deepcopy(meta)
        bad["releases"]["M"]["binaries"] = bad["releases"]["J"]["binaries"]
        with self.assertRaisesRegex(ValueError, "binary pin"):
            source.audit(bad, receipts, exports)
        with self.assertRaisesRegex(ValueError, "receipt"):
            source.audit(meta, receipts | {"M-build": receipts["J-build"]}, exports)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path, default=HERE.parent)
    parser.add_argument("--tests", action="store_true", help="handled by verify.py")
    results = parser.parse_args().results
    before = restore.parent(results)
    spans = restore.unpack(HERE / "drivers.xz", restore.DELTAS)
    kits = {pair: restore.apply(pair, before, spans[pair]) for pair in restore.KITS}
    meta, patches, receipts, context = source.inputs(results)
    trees, exports = source.recover(meta, patches, context)
    source.audit(meta, receipts, exports)
    unittest.main(argv=[sys.argv[0]])
