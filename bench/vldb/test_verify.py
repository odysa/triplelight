"""Isolated checks for the verification benchmarks."""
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
exe = Path(sys.argv[0])
if mode == "trace":
    with (exe.parent / "calls").open("a") as calls:
        print(exe.name, "scratch" if options else "ordinary", file=calls)
if mode == "signal" or (mode == "candidate_signal" and exe.name == "candidate"):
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
        self.candidate = self.top / "candidate"
        self.candidate.write_text(self.binary.read_text() + "# second binary\n")
        self.candidate.chmod(0o700)

    def compare(self, output, mode="", *extra):
        args = ["verify.py", str(self.binary), str(output), "--scratch", str(self.work),
                "--input", str(self.base), "--input", str(self.base), *extra]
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

    def test_two_builds_run_abba_in_each_mode_on_the_same_files(self):
        out = self.top / "two.json"
        self.compare(out, "trace", "--candidate", str(self.candidate))
        report = json.loads(out.read_text())
        self.assertTrue(report["complete"] and report["same_candidate"] and report["same_binary"])
        self.assertNotEqual(report["binary_sha256"], report["candidate_sha256"])
        self.assertNotIn(str(self.top), out.read_text())
        half = ["triplelight ordinary", "candidate ordinary", "triplelight scratch", "candidate scratch"]
        self.assertEqual((self.top / "calls").read_text().splitlines(), (half + half[::-1]) * 2)
        for case in report["inputs"]:
            self.assertTrue(case["input_unchanged"])
            for mode in ("ordinary", "scratch"):
                rows = [r for r in case["samples"] if r["mode"] == mode]
                self.assertEqual([r["label"] for r in rows], list("ABBA"))
                self.assertGreater(case["comparisons"][mode]["speedup"], 0)
        self.assertFalse(any(self.work.iterdir()))

    def test_scratch_only_records_candidate_failure(self):
        out = self.top / "failure.json"
        with self.assertRaises(RuntimeError):
            self.compare(out, "candidate_signal", "--candidate", str(self.candidate), "--mode", "scratch")
        report = json.loads(out.read_text())
        self.assertFalse(report["complete"])
        rows = report["inputs"][0]["samples"]
        self.assertEqual([(r["label"], r["mode"]) for r in rows], [("A", "scratch"), ("B", "scratch")])
        self.assertEqual(rows[-1]["signal"], signal.SIGTERM)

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
