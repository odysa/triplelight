import gzip
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

import hdt_layout as h


class Layout(unittest.TestCase):
    def test_independent_settings(self):
        expected = {"control": "RDFIDX05", "adaptive": "RDFIDX06",
                    "shared": "RDFPOS01", "combined": "RDFPOS02"}
        self.assertEqual(set(h.ARMS), set(expected))
        for name, magic in expected.items():
            flags = h.env_for(name)
            self.assertEqual(h.formats(name)["pos"], magic)
            self.assertEqual("TL_ADAPTIVE" in flags, name in ("adaptive", "combined"))
            self.assertEqual("TL_SHARED_POS" in flags, name in ("combined", "shared"))
            self.assertEqual(flags["TL_FAST_V5"], "0")

    def test_donor_traffic_counts_one_call_for_a_pair_and_clips_the_tail(self):
        from struct import pack
        from test_verify_frames import write_index
        with tempfile.TemporaryDirectory() as work:
            pos = Path(work) / "pos"
            pair = pack("<QBBHIHI", 24, 1, 0, 111, 0, 42, 99)
            tail = pack("<QBBHIHI", 135, 0, 0, 42, 99, 0, 0)
            write_index(pos, b"RDFPOS02", 257, [(1, (2, 1, 1), tail), (0, (1, 1, 256), pair)])
            self.assertEqual(h.pos_traffic(pos), dict(frames=2, pos_bytes=44, osp_calls=2,
                                                     osp_bytes=195, osp_frame_decodes=3, borrowed_rows=257))
            write_index(pos, b"RDFIDX05", 1, [(0, (1, 1, 1), pack("<QQQBBB", 1, 1, 1, 0, 0, 0))])
            self.assertEqual(h.pos_traffic(pos), dict(frames=1, pos_bytes=27, osp_calls=0,
                                                     osp_bytes=0, osp_frame_decodes=0, borrowed_rows=0))

            broken = pack("<QBBHIHI", 24, 1, 0, 111, 0, 0, 0)
            write_index(pos, b"RDFPOS01", 257, [(1, (2, 1, 1), tail), (0, (1, 1, 256), broken)])
            with self.assertRaisesRegex(ValueError, "invalid OSP"):
                h.pos_traffic(pos)

    def test_residency_history(self):
        mixed = iter([17, 12, 11, 2])
        success = iter([8, 0])
        self.assertEqual(h.cool(lambda: next(mixed)), [17, 12, 11])
        self.assertEqual(h.cool(lambda: next(success)), [8, 0])

    def test_peaks_are_pointwise(self):
        p = h.Peaks()
        p.observe([0, 5, 2, 10, 17, 98, 5, 2, 4])
        p.observe([3, 15, 11, 0, 26, 80, 4, 4, 6])
        p.observe([7, 20, 0, 0, 20, 90, 0, 0, 0])
        r = p.report()
        self.assertEqual((r["max_allocated"], r["max_temporary"], r["max_unlinked"]), (26, 12, 10))
        self.assertEqual((r["min_free"], r["max_gap_ns"]), (80, 4))
        with self.assertRaises(ValueError):
            p.observe([4, 0, 0, 0, 0, 0, 0, 0, 0])
        with self.assertRaises(ValueError):
            p.observe([8, 0, 5, 0, 0, 10, 5, 2, 1])

    def test_store_boundary_and_shared_inodes(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            store = path / "store"
            store.mkdir()
            runs = store / "sorting"
            runs.mkdir()
            for p in [store, runs]:
                (p / "spo").write_bytes(b"x" * 4100)
            os.link(runs / "spo", runs / "third")
            self.assertEqual(h.disk_usage(path, store, None),
                             [(store / "spo").stat().st_blocks * 512, (runs / "spo").stat().st_blocks * 512, 0])
            (runs / "fourth").symlink_to("spo")
            with self.assertRaises(ValueError):
                h.disk_usage(path, store, None)

    @unittest.skipUnless(sys.platform == "linux", "Linux procfs")
    def test_held_unlinked_and_foreign_inode(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp) / "new"
            d.mkdir()
            with (d / "tmp").open("wb") as first, (d.parent / "outside").open("wb") as other:
                for f in first, other:
                    f.write(b"x" * 8192)
                    f.flush()
                    os.unlink(f.name)
                wanted = os.fstat(first.fileno()).st_blocks * 512
                self.assertGreater(wanted, 0)
                self.assertEqual(h.disk_usage(d, d / "store", os.getpid()), [0, 0, wanted])

    @unittest.skipUnless(sys.platform == "linux", "Linux waitid and procfs")
    def test_measure_and_replay_success_failure_and_space_interruption(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data = root / "data"
            data.mkdir()
            for name, code, low in [("ok", 0, 0), ("err", 2, 0), ("space", 0, 1 << 62)]:
                script = f"import time,sys;time.sleep({1 if low else 0.03});sys.exit({code})"
                item = h.measure([sys.executable, "-c", script], os.environ.copy(), data, data / "store",
                                 root, name, interval=0.003, low=low)
                self.assertEqual(item["status"], -15 if low else code)
                self.assertEqual(item["low_space"], bool(low))
                self.assertGreater(item["wall_ns"], 0)
                ledger = h.Peaks()
                with gzip.open(root / f"{name}.jsonl.gz", "rt") as stream:
                    for line in stream:
                        ledger.observe(json.loads(line))
                for key, expected in ledger.report().items():
                    self.assertEqual(item[key], expected)


if __name__ == "__main__":
    unittest.main()
