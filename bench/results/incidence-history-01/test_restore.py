"""Verify exact recovery, failure behavior and optional independent checks."""
import argparse
import json
from pathlib import Path
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import restore
import smoke


class Checks(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.tmp = Path(scratch.name).resolve()

    def test_exact_manifests(self):
        out = self.tmp/"history"
        pins = restore.restore(BASE, out)
        self.assertEqual(pins, restore.validate(out))
        self.assertEqual(set(pins), {"src04", "src10", "src12", "src13", "compare"})
        for name, pin in pins.items():
            receipt = out/name/"SHA256SUMS"
            lines = receipt.read_text().splitlines()
            self.assertEqual(restore.digest(receipt.read_bytes()), pin)
            ordered = sorted(lines, key=lambda line: line[66:])
            self.assertEqual(ordered, (restore.KIT/"manifests"/(name+".sha256")).read_text().splitlines())
            self.assertEqual(name == "src13", lines != ordered)
        self.assertEqual((out/"compare/compare.rs").read_bytes(), (BASE/"six/compare.rs").read_bytes())
        self.assertFalse((out/"src04/aligned.rs").exists())
        self.assertTrue((out/"src13/scan/queue.rs").is_file())
        self.assertTrue((out/"src13/rank.rs").is_file())
        if FORMAT:
            for name in pins:
                source = "compare.rs" if name == "compare" else "main.rs"
                subprocess.run([os.environ.get("RUSTFMT", "rustfmt"), "--edition", "2024",
                                "--check", source], cwd=out/name, check=True)
        if COMPARE:
            subprocess.run([sys.executable, "-IBS", "-Werror", "tests.py", str(COMPARE)],
                           cwd=out/"compare", check=True, env={**os.environ, "TMPDIR": str(self.tmp)})
        self.assertEqual(pins, restore.validate(out))

    def test_existing_output_and_dangling_link(self):
        path = self.tmp/"existing"
        path.mkdir()
        marker = path/"file"
        marker.write_bytes(b"retained")
        with self.assertRaises(FileExistsError):
            restore.restore(BASE, path)
        self.assertEqual(marker.read_bytes(), b"retained")
        target, alias = self.tmp/"target", self.tmp/"alias"
        alias.symlink_to(target, target_is_directory=True)
        with self.assertRaises(ValueError):
            restore.restore(BASE, alias)
        self.assertFalse(target.exists())

    def test_changed_input_and_unexpected_members(self):
        base = self.tmp/"copy"
        for folder in ("src", "six"):
            shutil.copytree(BASE/folder, base/folder)
        output = self.tmp/"output"
        for name in ("src/pair.rs", "six/compare.rs"):
            path = base/name
            old = path.read_bytes()
            path.write_bytes(old + b" ")
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                restore.restore(base, output)
            self.assertFalse(output.exists())
            path.write_bytes(old)
        (base/"src/extra.rs").touch()
        with self.assertRaisesRegex(ValueError, "unexpected members"):
            restore.restore(base, output)
        self.assertFalse(output.exists())

    def test_patch_drift_rejected_before_execution(self):
        data = self.tmp/"kit"
        for folder in ("patches", "manifests"):
            shutil.copytree(restore.KIT/folder, data/folder)
        shutil.copyfile(restore.KIT/"receipts.json", data/"receipts.json")
        (data/"patches/src04.patch").write_bytes(b"changed")
        with patch.object(restore, "KIT", data), patch.object(restore.subprocess, "run") as run:
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                restore.restore(BASE, self.tmp/"fresh")
            run.assert_not_called()

    def test_changed_output(self):
        out = self.tmp/"history"
        restore.restore(BASE, out)
        (out/"src13/scan/queue.rs").write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            restore.validate(out)

    def test_numeric_order(self):
        rows = smoke.fixture()
        observed = json.loads((restore.KIT/"smoke.json").read_bytes())
        self.assertEqual(len(rows), observed["rows"])
        self.assertEqual(observed["streams"], 42)
        self.assertTrue(observed["rejected_corruption"])
        catalog = json.loads(restore.checked(restore.KIT/"receipts.json", restore.CATALOG))
        for name, tree in zip(("reader1", "reader2", "reader3", "enhanced"),
                              ("src04", "src10", "src12", "src13"), strict=True):
            self.assertEqual(observed["binaries"][name],
                             catalog[tree]["reference_binaries"]["aarch64-apple-darwin"])
        self.assertEqual(rows, sorted(set(rows)))
        for order in smoke.ORDERS:
            stream = smoke.wire(rows, order)
            self.assertEqual(restore.digest(stream), observed["orders"][order])
            fields = list(smoke.ROW.iter_unpack(stream))
            self.assertEqual(fields, sorted(set(fields)))
            self.assertNotEqual(stream, b"".join(sorted(map(lambda r: smoke.ROW.pack(*r), fields))))
            canonical = sorted(tuple(r[order.index(k)] for k in "SPO") for r in fields)
            self.assertEqual(canonical, rows)


BASE = restore.BASE
FORMAT = False
COMPARE = None
if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=Path, default=BASE)
    parser.add_argument("--rustfmt", action="store_true")
    parser.add_argument("--compare", type=Path, help="prebuilt numeric comparator")
    args, rest = parser.parse_known_args()
    BASE = args.base.resolve(strict=True)
    FORMAT = args.rustfmt
    COMPARE = args.compare.resolve(strict=True) if args.compare else None
    unittest.main(argv=[sys.argv[0], *rest])
