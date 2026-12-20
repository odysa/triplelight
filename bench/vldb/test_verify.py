"""Isolated checks for the same-binary verification benchmark."""
import contextlib
import io
import json
import os
from pathlib import Path
import signal
import sys
import tempfile
import unittest
from unittest.mock import patch

if __package__:
    from . import verify
else:
    import verify


class VerifyTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.top = Path(tmp.name)
        self.work = self.top / "scratch"
        self.work.mkdir()
        self.base = self.top / "dataset"
        self.base.mkdir()
        (self.base / "MANIFEST").write_bytes(b"1234")
        self.binary = self.top / "triplelight"
        self.binary.write_text("""#!/usr/bin/env python3
import os, signal, sys
from pathlib import Path
cmd, base, cache, *options = sys.argv[1:]
assert cmd == "verify" and cache == "--cache-mb=128"
mode = os.environ["TEST_VERIFY_FAULT"]
if mode == "signal":
    os.kill(os.getpid(), signal.SIGTERM)
if options:
    assert len(options) == 1 and options[0].startswith("--scratch=")
    work = Path(options[0].split("=", 1)[1])
    assert work.is_dir() and not any(work.iterdir())
    if mode == "leak":
        (work / "foreign").touch()
if mode == "mutation":
    (Path(base) / "MANIFEST").write_bytes(b"XXXX")
print("snapshot verified")
print("MANIFEST", 6 if mode == "wrong" else 4, "bytes")
""")
        self.binary.chmod(0o700)

    def compare(self, output, mode=""):
        args = ["verify.py", str(self.binary), str(output), "--scratch", str(self.work),
                "--input", str(self.base), "--input", str(self.base)]
        with (patch.object(sys, "argv", args), patch.dict(os.environ, TEST_VERIFY_FAULT=mode),
              patch.object(verify, "boot_id", return_value="boot"), contextlib.redirect_stdout(io.StringIO())):
            verify.main()

    def test_same_inputs_same_cache_clean_scratch_and_no_paths(self):
        out = self.top / "report.json"
        self.compare(out)
        text = out.read_text()
        self.assertNotIn(str(self.top), text)
        report = json.loads(text)
        self.assertTrue(report["complete"] and report["same_boot"] and report["same_binary"])
        self.assertEqual(len(report["inputs"]), 2)
        for case in report["inputs"]:
            self.assertTrue(case["input_unchanged"])
            self.assertEqual([row["label"] for row in case["samples"]], list("ABBA"))
            self.assertTrue(all(row["verified"] and row["scratch_empty"] for row in case["samples"]))
        self.assertFalse(any(self.work.iterdir()))
        with self.assertRaises(FileExistsError):
            self.compare(out)
        self.assertEqual(out.read_text(), text)

    def test_invalid_receipts_mutation_signal_and_leaks_stop_comparison(self):
        for mode in ("wrong", "signal", "leak", "mutation"):
            with self.subTest(mode=mode):
                out = self.top / (mode + ".json")
                with self.assertRaises(RuntimeError):
                    self.compare(out, mode)
                report = json.loads(out.read_text())
                self.assertFalse(report["complete"])
                case = report["inputs"][0]
                last = case["samples"][-1]
                if mode == "signal":
                    self.assertEqual(last["signal"], signal.SIGTERM)
                elif mode == "leak":
                    self.assertFalse(last["scratch_empty"])
                    self.assertEqual(len(list(self.work.glob("*/foreign"))), 1)
                elif mode == "mutation":
                    self.assertFalse(case["input_unchanged"])
                else:
                    self.assertFalse(last["verified"])

    def test_unlinked_fd_sample_deduplicates_and_ignores_other_paths(self):
        fds = self.top / "fds"
        fds.mkdir()
        path = self.work / ".triplelight-verify-test (deleted)"
        path.write_bytes(b"x" * 12345)
        for name in ("3", "4"):
            (fds / name).symlink_to(path)
        (fds / "5").symlink_to(self.binary)
        (fds / "6").symlink_to(self.work / ".triplelight-verify-gone")
        expected = (True, path.stat().st_blocks * 512, path.stat().st_size)
        self.assertEqual(verify.scratch_usage(fds, self.work), expected)
