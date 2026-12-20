"""Reject plausible but incomplete or unpaired physical-layout evidence."""
from copy import deepcopy
import json
import os
from unittest.mock import patch
from types import SimpleNamespace
from pathlib import Path
import unittest
from tempfile import TemporaryDirectory

from layout_report import read_samples, report, sequence, validate_frames
from layout_trials import EXECUTABLES, FILES, NAMES, controls, formats, parity, schedule, settings
from worker import worker_env


class LayoutReceipt(unittest.TestCase):
    def setUp(self):
        names = ["main", "control", "shared"]
        order = [list(item) for item in schedule(names, 1)]
        self.meta = dict(policies={name: list(NAMES[name]) for name in names},
                         releases={name: name == "main" for name in names}, builds=order,
                         query_blocks=1, runs=1, triples=12, max_rows=5, query_sha256={"sample": "0" * 64})
        self.ledger = []
        for n, arm in order:
            files = {name: dict(bytes=2, sha256="a" * 64) for name in FILES}
            self.ledger.append(dict(kind="build", arm=arm, block=n, label=arm, files=files, samples=3,
                                    sample_period_ms=25, peak_allocated_bytes=64, peak_temporary_bytes=32,
                                    peak_rss_bytes=128, store_bytes=12, bytes_per_triple=1, cpu_s=4, wall_s=2,
                                    triples_per_s=6, verify=dict(label=arm, wall_s=1)))
        for mode in ("ids", "http"):
            for n, arm in order:
                for i in range(2):
                    self.ledger.append(dict(kind="query", mode=mode, block=n, query="sample", repeat=i,
                                            arm=arm, start=1, startup_ns=50, resident_bytes=0,
                                            hwm_bytes=80, read_bytes=10 + 2 * i, status="ok",
                                            typed=[2, "a"*64], wall_ns=100, ids_ns=30, http_ns=40))

    def run_check(self):
        return read_samples(deepcopy(self.meta), iter(deepcopy(self.ledger)))

    def test_v5_switch_scoped_to_fresh_workers(self):
        inherited = {"TL_FAST_V5": "1", "TL_CRJ": "x", "TL_POS_CALLS_PER_K": "1",
                     "TRIPLELIGHT_SCRATCH_DIR": "inherited"}
        with patch.dict(os.environ, inherited):
            with controls("off", "off", "root"):
                self.assertNotIn("TL_FAST_V5", os.environ)
            for name in NAMES:
                for stage in ("build", "query"):
                    with controls("off", "off", "root", settings(name)[stage]):
                        worker = worker_env(SimpleNamespace())
                        self.assertEqual(worker["TL_FAST_V5"], "1" if name == "packing" else "0")
                        self.assertNotIn("TL_CRJ", os.environ)
                        self.assertNotIn("TL_POS_CALLS_PER_K", os.environ)
                        self.assertEqual(os.environ["TRIPLELIGHT_SCRATCH_DIR"], "root")
                    self.assertEqual({k: os.environ[k] for k in inherited}, inherited)

    def test_packing_pair_and_adaptive_identity(self):
        names = ["main", "packing_control", "packing", "gap", "dictionary", "adaptive", "combined"]
        meta = dict(self.meta, policies={a: list(NAMES[a]) for a in names},
                    settings={a: settings(a) for a in names}, builds=[list(i) for i in schedule(names, 1)],
                    releases={a: dict.fromkeys(EXECUTABLES, ("a" if a == "main" else "b")*64) for a in names})
        self.assertEqual(sequence(meta), names)
        for name in names[1:]:
            changed = deepcopy(meta)
            changed["releases"][name]["wdbench-ids"] = "c"*64
            with self.assertRaises(RuntimeError):
                sequence(changed)
        for stage in ("build", "query"):
            changed = deepcopy(meta)
            changed["settings"]["packing"][stage]["TL_FAST_V5"] = "0"
            with self.assertRaisesRegex(RuntimeError, "environment"):
                sequence(changed)
        changed = deepcopy(meta)
        changed["releases"]["main"]["triplelight"] = "b"*64
        with self.assertRaisesRegex(RuntimeError, "separate"):
            sequence(changed)
        del meta["settings"]
        with self.assertRaisesRegex(RuntimeError, "environment"):
            sequence(meta)
        with self.assertRaisesRegex(RuntimeError, "lossless"):
            parity({"main": {"dictionary.unified": 1, "spo": 1}}, "packing_control",
                   {"dictionary.unified": 1, "spo": 2})

    def test_frame_selection_and_wire_labels(self):
        names = ["main", "packing_control", "packing", "adaptive", "combined"]
        meta = dict(policies=dict.fromkeys(names), triples=1099)
        frames = {arm: [dict(order=k, rows=1099, checked_rows=331, checked_blocks=2,
                             full=False, checked_sha256="a"*64, formats=["RDFIDX05", v])
                        for k, v in formats(arm).items()] for arm in names[1:]}
        self.assertEqual(frames["combined"][-1]["formats"], ["RDFIDX05", "RDFPOS02"])
        validate_frames(frames, meta, 1)
        for field, value in [("checked_blocks", 1), ("checked_rows", 500), ("checked_sha256", "b"*64),
                             ("formats", ["RDFIDX05", "RDFIDX06"])]:
            changed = deepcopy(frames)
            changed["combined"][-1][field] = value
            with self.assertRaises(RuntimeError):
                validate_frames(changed, meta, 1)

    def test_separates_worker_reads_and_startup(self):
        results = self.run_check()
        self.assertEqual(results["ids_cold"]["main"]["read_bytes"], 20)
        self.assertEqual(results["http_warm"]["control"]["read_bytes"], 4)
        self.assertAlmostEqual(results["ids_cold"]["shared"]["serial_qps_with_startup"], 1e9/150)
        self.assertEqual(results["builds"]["control"]["triples_per_s"], 6)
        self.ledger[-1]["status"] = "timeout"
        result = self.run_check()
        self.assertEqual(result["excluded"], ["sample"])
        self.assertEqual(result["http_warm"]["main"]["outcomes"]["timeout"], 1)
        self.assertNotIn("serial_qps", result["ids_cold"]["shared"])

    def test_inconsistent_answer_and_timing(self):
        for field, value, reason in (("typed", [0, "b" * 64], "bag drift"), ("resident_bytes", 4096, "resident"),
                                     ("read_bytes", 9, "physical reads"), ("start", 2, "worker"),
                                     ("repeat", 0, "reordered"), ("id_rows", 3, "bad answer")):
            with self.subTest(field=field):
                original = self.ledger[-1]
                self.ledger[-1] = dict(original, **{field: value})
                with self.assertRaisesRegex(RuntimeError, reason):
                    self.run_check()
                self.ledger[-1] = original
        self.ledger.pop()
        with self.assertRaisesRegex(RuntimeError, "missing"):
            self.run_check()

    def test_substituted_tool_or_layout(self):
        self.meta["releases"]["control"] = "different"
        with self.assertRaisesRegex(RuntimeError, "substitution"):
            self.run_check()
        self.meta["releases"]["control"] = False
        self.ledger[1]["files"]["pos"]["sha256"] = "c" * 64
        with self.assertRaisesRegex(RuntimeError, "lossless"):
            self.run_check()

    def test_changed_seal(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "complete.json").write_text(json.dumps({"samples.jsonl": "x", "setup.json": "y"}))
            (root / "samples.jsonl").write_text("changed")
            with self.assertRaisesRegex(RuntimeError, "changed"):
                report(root)


if __name__ == "__main__":
    unittest.main()
