"""Reject altered archives, paths, context, metadata and equivalent-looking edits."""

import argparse
from copy import deepcopy
import lzma
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bridge


class BridgeTests(unittest.TestCase):
    def test_exactly_three(self):
        before, after = trees["K"], trees["G"]
        self.assertEqual(set(before), set(after))
        self.assertEqual(sorted(p for p in before if before[p] != after[p]), edits)
        self.assertTrue(set(edits).isdisjoint(trees["stock"]))
        self.assertEqual(bridge.relative(after, delta, edits, overlay, True), before)

    def test_archive(self):
        snapshot = blobs[bridge.WD + "integration.json.xz"]
        for data in (snapshot[:-7], snapshot + snapshot):
            with self.assertRaises((ValueError, lzma.LZMAError)):
                bridge.integrated(data)
        with self.assertRaises(ValueError):
            bridge.unpack(snapshot, 1024)
        with self.assertRaises(ValueError):
            bridge.integrated(lzma.compress(bridge.unpack(snapshot, 1 << 20) + b" "))

    def test_no_fuzzy_or_unlisted_edits(self):
        for bad in (delta + delta, delta.replace(b"--- a/", b"--- a/../", 1),
                    delta.replace(b"+++ b/", b"+++ b/other/", 1),
                    delta.replace(b"@@ -22,6", b"@@ -23,6", 1),
                    delta.replace(b" pub(super) fn bytes", b" pub(super) fn other", 1)):
            self.assertNotEqual(bad, delta)
            with self.assertRaises(ValueError):
                bridge.relative(trees["K"], bad, edits, overlay)

    def test_resealed_content(self):
        # Even a consistent forward/reverse edit has to reconstruct
        # the cumulative G digest independently pinned by the experiment.
        bad = delta.replace(b"+const PAGE: usize = 512;", b"+const PAGE: usize = 513;")
        self.assertNotEqual(bad, delta)
        variant = deepcopy(ident)
        variant["delta"]["sha256"] = bridge.digest(bad)
        with self.assertRaisesRegex(ValueError, "G cumulative patch"):
            bridge.reconstruct(variant, blobs, bad, overlay, history)

    def test_nonregular_addition(self):
        marker = f"a/{edits[0]} b/{edits[0]}\nnew file mode 100644".encode()
        bad = patches["K"].replace(marker, marker[:-3] + b"755")
        with self.assertRaisesRegex(ValueError, "regular addition"):
            bridge.cumulative(bad, trees["G"], edits, overlay)

    def test_untouched_source_and_locks(self):
        bad = dict(blobs)
        key = bridge.WD + "source/stock.sha.xz"
        manifest = bridge.unpack(bad[key], 128 << 10)
        bad[key] = lzma.compress(manifest.replace(b"  Cargo.lock", b"  Cargo.LOCK"))
        with self.assertRaisesRegex(ValueError, "stock manifest"):
            bridge.reconstruct(ident, bad, delta, overlay, history)
        variant = deepcopy(ident)
        variant["variants"]["G"]["source_sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "G source manifest"):
            bridge.reconstruct(variant, blobs, delta, overlay, history)

    def test_context_and_blob(self):
        for arm in ("K", "G"):
            patch = patches[arm]
            for old, new in ((b" 100644", b" 100755"), (b"index 6db79", b"index 0db79")):
                bad = patch.replace(old, new, 1)
                self.assertNotEqual(bad, patch)
                with self.assertRaises(ValueError):
                    overlay.apply(trees["stock"], bad, trees[arm])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path)
    parser.add_argument("--history", type=Path, help="handled by the main verifier")
    args = parser.parse_args()
    ident, blobs, delta, overlay, history = bridge.load(args.results)
    edits = ident["delta"]["edits"]
    trees, patches = bridge.reconstruct(ident, blobs, delta, overlay, history)
    unittest.main(argv=[sys.argv[0]])
