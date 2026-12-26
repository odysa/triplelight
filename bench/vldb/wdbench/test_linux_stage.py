"""The optional RDFSNAP8 sidecar is published only at the store root."""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from linux_stage import PUBLISHED, capture, disk, main, unlinked, unlinked_summary


class StageFiles(unittest.TestCase):
    def test_optional_sidecar_and_private_scratch(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in PUBLISHED - {"values"}:
                (root / name).write_bytes(b"x")
            self.assertEqual((disk(root)["logical"], disk(root)["temp"]), (6, 0))
            (root / "values").write_bytes(b"sidecar")
            scratch = root / ".sort"
            scratch.mkdir()
            (scratch / "values").write_bytes(b"run")
            sizes = disk(root)
            self.assertEqual((sizes["logical"], sizes["temp"], sizes["files"]), (16, 3, 8))
            self.assertEqual(sizes["temp_allocated"], (scratch / "values").stat().st_blocks * 512)
            # A verify stage samples a distinct scratch root. Nothing there is published.
            self.assertEqual(disk(root, ())["temp"], 16)

    def test_build_receipt_records_known_flags_and_exact_final_sizes(self):
        def build(cmd, root, interval, published, *, sample_unlinked):
            self.assertFalse(sample_unlinked)
            root.mkdir()
            for name in published:
                (root / name).write_bytes(name.encode())
            return dict(status=0, wall_ns=10)

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            receipt = root / "build.json"
            (root / "sha").write_text("a" * 40)
            flags = dict(TL_BUILD_TRACE="stages", TL_CODED_SPO="segments", TL_VALUE_IDS="source")
            argv = ["linux_stage.py", "build", tmp, "input.hdt", str(root / "store"), "unused", str(receipt)]
            with (
                patch("sys.argv", argv),
                patch.dict("os.environ", flags | {"UNRELATED": "private"}, clear=True),
                patch("linux_stage.os.sched_getaffinity", create=True, return_value={0}),
                patch("linux_stage.sha", return_value="b" * 64),
                patch("linux_stage.capture", side_effect=build),
            ):
                self.assertEqual(main(), 0)
            data = json.loads(receipt.read_text())
            self.assertEqual(data["build_env"], flags)
            self.assertEqual(data["published_bytes"], {name: len(name) for name in PUBLISHED})


class UnlinkedScratch(unittest.TestCase):
    def test_unlinked_inode_once_across_fds_and_name_race(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            path = root / ".triplelight-verify-test"
            with path.open("w+b") as private, (root / "still-open").open("w+b") as named:
                private.write(b"sample")
                private.flush()
                seen = set()
                disk(root, (), seen)
                path.unlink()
                info = os.fstat(private.fileno())
                self.assertEqual(info.st_nlink, 0)
                with os.fdopen(os.dup(private.fileno()), "rb") as duplicate:
                    def descriptor(file, target):
                        fd = Mock()
                        fd.stat.side_effect = lambda: os.fstat(file.fileno())
                        fd.target = str(target) + " (deleted)"
                        return fd

                    directory = Mock()
                    directory.iterdir.return_value = [
                        descriptor(private, path), descriptor(duplicate, path),
                        descriptor(named, root / "still-open"),
                    ]
                    with patch("linux_stage.os.readlink", side_effect=lambda fd: fd.target):
                        self.assertEqual(unlinked(directory, root, set()),
                                         dict(files=1, logical=6, allocated=512 * info.st_blocks))
                        self.assertEqual(unlinked(directory, root, seen)["files"], 0)
                        directory.iterdir.return_value = [descriptor(private, Path(tmp + "-outside") / "other")]
                        self.assertEqual(unlinked(directory, root, set())["files"], 0)
                    if Path("/proc/self/fd").is_dir():
                        self.assertEqual(unlinked(Path("/proc/self/fd"), root, set())["logical"], 6)

    def test_closed_and_inaccessible_descriptors(self):
        directory = Mock()
        directory.iterdir.return_value = [Mock()]
        with patch("linux_stage.os.readlink", side_effect=FileNotFoundError):
            self.assertEqual(unlinked(directory, Path("/tmp"), set())["files"], 0)
        directory.iterdir.side_effect = PermissionError()
        self.assertIsNone(unlinked(directory, Path("/tmp"), set()))

    def test_combine_concurrent_sizes_only(self):
        def size(n):
            return dict(files=int(n > 0), logical=n, allocated=2 * n)
        samples = [(i, size(n) | dict(temp=n, temp_allocated=2 * n)) for i, n in enumerate((100, 30, 0))]
        result = unlinked_summary(samples, [size(0), size(80), size(0)])
        self.assertEqual(result["peak"], size(80))
        self.assertEqual(result["peak_with_named"],
                         dict(files=2, logical=110, allocated=220, temp=110, temp_allocated=220))
        missing = unlinked_summary(samples, [None, None, size(0)])
        self.assertEqual(missing["missed"], 2)
        self.assertIsNone(missing["peak"])
        self.assertIsNone(missing["peak_with_named"])

    def test_optional_accounting_keeps_named_samples_unchanged(self):
        with (
            TemporaryDirectory() as tmp,
            patch("linux_stage.cgroup", return_value={}),
            patch("linux_stage.sha", return_value="b" * 64),
            patch("linux_stage.subprocess.Popen", return_value=Mock(pid=123, returncode=0)),
            patch("linux_stage.unlinked", return_value=dict(files=1, logical=7, allocated=512)) as scan,
        ):
            root = Path(tmp)
            base = capture(["verify"], root, 0.25, ())
            self.assertNotIn("unlinked", base)
            scan.assert_not_called()
            monitored = capture(["verify"], root, 0.25, (), sample_unlinked=True)
            scan.assert_called_once_with(Path("/proc/123/fd"), root.resolve(), set())
            self.assertEqual(monitored["peak"], base["peak"])
            self.assertEqual(monitored["unlinked"]["peak_with_named"]["temp"], 7)
            self.assertEqual(len(monitored["unlinked"]["samples"]), len(monitored["samples"]))
