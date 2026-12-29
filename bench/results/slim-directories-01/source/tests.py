"""Source and rank controls. Requires only the Python standard library and this packet."""

import csv
from pathlib import Path
import re
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ranks
import trees
import verify


class Files(unittest.TestCase):
    def test_context_and_line_numbers(self):
        src = b"foo\nbar\n"
        hunk = b"@@ -1,2 +1,2 @@\n foo\n-bar\n+baz\n"
        self.assertEqual(trees.apply_hunks(src, hunk), b"foo\nbaz\n")
        for bad in (
            hunk.replace(b"bar", b"bat"),
            hunk.replace(b"+1,2", b"+2,2"),
            hunk[:-1],
            hunk.replace(b"-1,2", b"-1,3"),
            b"noise\n" + hunk,
        ):
            with self.assertRaises(ValueError):
                trees.apply_hunks(src, bad)

    def test_source_creation_and_rename(self):
        a, b = (
            trees.STORAGE + name for name in (b"disk_index/version.rs", b"disk_index/version/mod.rs")
        )

        def oid(s):
            return trees.object_id("blob", s)

        contents = b"one\n"
        entries = {a: (b"100644", oid(contents))}
        blob = b"two\n"
        patch = (
            b"diff --git a/"
            + a
            + b" b/"
            + b
            + b"\nsimilarity index 50%\nrename from "
            + a
            + b"\nrename to "
            + b
            + b"\nindex "
            + oid(contents)[:9].encode()
            + b".."
            + oid(blob)[:9].encode()
            + b" 100644\n--- a/"
            + a
            + b"\n+++ b/"
            + b
            + b"\n@@ -1 +1 @@\n-one\n+two\n"
        )
        update, after, _ = trees.overlay(entries, {a: contents}, patch)
        self.assertEqual(after, {b: blob})
        self.assertEqual(update, {b: (b"100644", oid(blob))})
        for bad in (
            patch.replace(b"rename from", b"rename lost"),
            patch.replace(b"+two", b"+bad"),
            patch.replace(b"disk_index", b"../outside"),
        ):
            with self.assertRaises(ValueError):
                trees.overlay(entries, {a: contents}, bad)
        new = (
            b"diff --git a/"
            + a
            + b" b/"
            + a
            + b"\nnew file mode 100644\nindex 000000000.."
            + oid(blob)[:9].encode()
            + b"\n--- /dev/null\n+++ b/"
            + a
            + b"\n@@ -0,0 +1 @@\n+two\n"
        )
        self.assertEqual(trees.overlay({}, {}, new)[1], {a: blob})
        with self.assertRaises(ValueError):
            trees.overlay(entries, {a: contents}, new)

    def test_readonly_manifest_and_export(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "fresh"
            data = {b"a/file.rs": b"line\n"}
            trees.export(data, root)
            marker = root / "SHA256SUMS"
            marker.write_bytes(trees.checksum_file(data, False))
            self.assertEqual(verify.manifest(root), {"a/file.rs"})
            with self.assertRaises(FileExistsError):
                trees.export(data, root)
            with self.assertRaises(ValueError):
                trees.export({b"../bad": b""}, root.parent / "bad")
            (root / "a/file.rs").write_bytes(b"changed")
            with self.assertRaises(ValueError):
                verify.manifest(root)

    def test_preserved_regressions(self):
        root = verify.HERE
        patches = verify.read_patches(verify.document(root / "sources.json"))
        with (root / "history/cases.tsv").open(encoding="ascii") as stream:
            tests = list(csv.DictReader(stream, delimiter="\t"))
        self.assertEqual(len(tests), 9)
        failed = [r for r in tests if r["regression"] == "FAILED"]
        self.assertEqual(len(failed), 3)
        self.assertTrue(all(not r["revision1"] for r in failed))
        for stage, body in patches.items():
            labels = {r["test"] for r in tests if r[stage]}
            actual = set(re.findall(r"(?m)^\+#\[test\]\n\+fn ([a-z_0-9]+)\(", body.decode()))
            self.assertEqual(actual, labels, stage)
        for row in tests:
            self.assertEqual(row["historical-linux"], row["historical"])
            self.assertEqual(row["revision5-linux"], row["revision5"])
            self.assertEqual(row["revision5"], "ok")
        with (root / "history/checks.tsv").open(encoding="ascii") as stream:
            checks = list(csv.DictReader(stream, delimiter="\t"))
        self.assertEqual(len(checks), 41)
        failures = {(r["stage"], r["check"], int(r["exit"])) for r in checks if int(r["exit"])}
        self.assertEqual(
            failures,
            {
                ("initial-format", "fmt", 1),
                ("historical", "deslop", 1),
                ("regression", "slim", 101),
                ("revision2", "clippy", 101),
                ("revision3", "deslop", 1),
                ("revision4", "deslop", 1),
                ("historical-linux-initial", "unit", 101),
            },
        )


class Ranges(unittest.TestCase):
    def test_all_two_byte_combinations(self):
        for suffix in range(1, 257):
            for continuation in range(256):
                lo, hi = ranks.recover(1, 3, 1024, suffix - 1, continuation, 4)
                self.assertEqual((lo, hi), (512 - suffix, 768 + continuation))

    def test_eof_single_and_shared_boundary(self):
        for lengths in ((1,), (256,), (257,), (512,), (511, 1), (255, 512, 512, 1), (5, 507, 256, 513)):
            census = ranks.Fences()
            for key, n in enumerate(lengths):
                for _ in range(n):
                    census.push(key)
            layout = census.finish()
            self.assertEqual(layout.rows, sum(lengths))
            if lengths == (512,):
                self.assertEqual(census.ranges, {0: (0, 512)})
                self.assertEqual(layout.endpoints, 1)
            if lengths == (255, 512, 512, 1):
                self.assertEqual(census.ranges, {1: (255, 767), 2: (767, 1279)})

    def test_wrong_offset_or_bad_order(self):
        census = ranks.Fences()
        for key in [1] * 512 + [2] * 256:
            census.push(key)
        census.tail[0] = 0
        with self.assertRaises(ValueError):
            census.finish()
        with self.assertRaises(ValueError):
            census.push(1)
        with self.assertRaises(ValueError):
            ranks.recover(0, 2, 512, 255, 1, 2)


if __name__ == "__main__":
    unittest.main()
