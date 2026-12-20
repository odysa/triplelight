"""Isolated checks for the optional build-space sampler."""
import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

if __package__:
    from . import storage
else:
    import storage


class BuildSpaceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = Path(tmp.name) / "store"

    def test_shards_can_finish_in_any_order(self):
        record = "[dedup shard {}] triples=22 local_ids=9 slots=8 lookback=5 record_bytes_to_sort=123"
        data = "\n".join(["build", record.format(2), record.format(0), record.format(1)])
        rows = storage.shard_trace(data)
        self.assertEqual([row["shard"] for row in rows], [0, 1, 2])
        self.assertEqual(sum(row["local_ids"] for row in rows), 27)
        for bad in ["", record.format(1), record.format(1) + "\n" + record.format(1)]:
            with self.assertRaises(RuntimeError):
                storage.shard_trace(bad)

    def test_allocated_blocks_include_scratch_and_skip_links(self):
        self.assertEqual(storage.allocated_bytes(self.store), 0)
        scratch = self.store / ".scratch"
        scratch.mkdir(parents=True)
        run = scratch / "run"
        with run.open("wb") as stream:
            stream.seek(1 << 23)
            stream.write(b"x")
        output = self.store / "spo"
        output.write_bytes(b"x" * 4096)
        os.link(run, self.store / "same-inode")
        outside = self.store.parent / "outside"
        outside.write_bytes(b"x" * 65536)
        (self.store / "external").symlink_to(outside)
        link = self.store / "loop"
        link.symlink_to(self.store.parent)
        want = sum(p.stat().st_blocks * 512 for p in [self.store, scratch, run, output])
        self.assertEqual(storage.allocated_bytes(self.store), want)
        self.assertEqual(storage.allocated_bytes(link), 0)

    def test_run_disappearing_after_enumeration(self):
        self.store.mkdir()
        run = self.store / "run"
        run.write_bytes(b"x" * 4096)
        original = os.stat

        def remove_before_stat(name, *args, **kwargs):
            if name == "run":
                run.unlink(missing_ok=True)
            return original(name, *args, **kwargs)

        with patch.object(os, "stat", remove_before_stat):
            actual = storage.allocated_bytes(self.store)
        self.assertFalse(run.exists())
        self.assertEqual(actual, self.store.stat().st_blocks * 512)

    def test_sampled_peak_retains_a_transient_run_and_counts_final_scan(self):
        observed = threading.Event()
        live = threading.Event()

        def read_space(_):
            if live.is_set():
                observed.set()
                return 4096
            return 512

        def build(*_):
            live.set()
            self.assertTrue(observed.wait(5))
            live.clear()
            return {"wall_s": 0.25}

        with patch.object(storage, "measure", build), patch.object(storage, "allocated_bytes", read_space):
            result = storage.measure_build("A", [], self.store, 1)
        self.assertEqual(result["peak_sampled_allocated_bytes"], 4096)
        self.assertEqual(result["sample_space_ms"], 1)
        self.assertGreaterEqual(result["space_samples"], 2)
        self.assertEqual(result["wall_s"], 0.25)

    def test_disabled_mode_does_no_scans_and_short_build_gets_a_final_scan(self):
        with patch.object(storage, "measure", side_effect=lambda *_: {"wall_s": 0.1}), \
                patch.object(storage, "allocated_bytes", return_value=512) as read:
            self.assertEqual(storage.measure_build("B", [], self.store, None), {"wall_s": 0.1})
            read.assert_not_called()
            result = storage.measure_build("B", [], self.store, 60000)
            read.assert_called_once_with(self.store)
            self.assertEqual(result["space_samples"], 1)
            self.assertEqual(result["peak_sampled_allocated_bytes"], 512)

    def test_scan_errors_are_not_reported_as_zero_space(self):
        with patch.object(storage, "measure", return_value={}), \
                patch.object(storage, "allocated_bytes", side_effect=PermissionError):
            with self.assertRaises(PermissionError):
                storage.measure_build("A", [], self.store, 60000)


if __name__ == "__main__":
    unittest.main()
