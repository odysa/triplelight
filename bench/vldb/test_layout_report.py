"""Reject plausible but incomplete or unpaired physical-layout evidence."""
from copy import deepcopy
import json
import os
from unittest.mock import patch
from pathlib import Path
import unittest
from tempfile import TemporaryDirectory

from layout_report import read_samples, report, sequence, validate_frames
from layout_trials import FILES, NAMES, controls, parity, schedule, settings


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

    def test_layout_controls_do_not_cross_workers(self):
        with patch.dict(os.environ, {"TL_POS_GROUP_KIB":"3", "TL_PACKED_TAIL":"full", "TL_CRJ":"paired"}):
            with controls("off", "off", ".", settings("coalesced")["query"]):
                self.assertEqual(os.environ["TL_POS_COALESCE_BYTES"], "128")
                for key in ("TL_POS_GROUP_KIB", "TL_PACKED_TAIL", "TL_CRJ"):
                    self.assertNotIn(key, os.environ)
            self.assertEqual(os.environ["TL_POS_GROUP_KIB"], "3")
        with self.assertRaisesRegex(RuntimeError, "byte-equivalent"):
            parity({"sliced":{"pos":"original"}}, "direct", {"pos":"changed"})

    def test_cap_controls_are_persisted_and_not_inherited(self):
        names = ["main", "adaptive", "direct_coalesced", "cap500", "cap1000"]
        meta = dict(policies={name: list(NAMES[name]) for name in names},
                    releases={name: NAMES[name][0] for name in names},
                    settings={name: settings(name) for name in names},
                    builds=[list(item) for item in schedule(names, 1)],
                    query_blocks=0, runs=1, triples=65537)
        self.assertEqual(sequence(meta), names)
        for arm, cap in (("cap500", "500"), ("cap1000", "1000")):
            self.assertEqual(NAMES[arm], ("cap", "cap", "all"))
            self.assertEqual(settings(arm), dict(build={"TL_POS_CALLS_PER_K": cap,
                                                        "TL_POS_READS_PER_K": "1000"}, query={}))
            with patch.dict(os.environ, {"TL_POS_COALESCE_BYTES": "128", "TL_POS_CALLS_PER_K": "0"}):
                with controls("cap", "all", ".", settings(arm)["build"]):
                    self.assertNotIn("TL_POS_COALESCE_BYTES", os.environ)
                    self.assertEqual(os.environ["TL_POS_CALLS_PER_K"], cap)
                with controls("off", "off", ".", settings(arm)["query"]):
                    self.assertNotIn("TL_POS_COALESCE_BYTES", os.environ)
                    self.assertNotIn("TL_POS_CALLS_PER_K", os.environ)
        meta["settings"]["cap500"]["build"]["TL_POS_CALLS_PER_K"] = "1000"
        with self.assertRaisesRegex(RuntimeError, "environment"):
            sequence(meta)

    def test_profile_build_controls_and_equivalence(self):
        names = ["main", "profile500", "cap1000", "cap500", "profile1000"]
        meta = dict(policies={name: list(NAMES[name]) for name in names},
                    releases={name: NAMES[name][0] for name in names},
                    settings={name: settings(name) for name in names},
                    builds=[list(item) for item in schedule(names, 1)],
                    query_blocks=0, runs=1, triples=65537)
        self.assertEqual(sequence(meta), names)
        for limit in ("500", "1000"):
            measured, control = "profile" + limit, "cap" + limit
            self.assertEqual(NAMES[measured], ("profile", "cap", "all"))
            expected = settings(control)
            expected["build"]["TL_POS_PROFILE"] = "measure"
            self.assertEqual(settings(measured), expected)
            with patch.dict(os.environ, {"TL_POS_PROFILE": "full"}):
                with controls("cap", "all", ".", settings(measured)["build"]):
                    self.assertEqual(os.environ["TL_POS_PROFILE"], "measure")
                with controls("cap", "all", ".", settings(control)["build"]):
                    self.assertNotIn("TL_POS_PROFILE", os.environ)
                with controls("off", "off", ".", settings(measured)["query"]):
                    self.assertNotIn("TL_POS_PROFILE", os.environ)
            for a, b in ((measured, control), (control, measured)):
                parity({a: {"pos": "same"}}, b, {"pos": "same"})
                with self.assertRaisesRegex(RuntimeError, "changed"):
                    parity({a: {"pos": "different"}}, b, {"pos": "same"})
        del meta["settings"]["profile500"]["build"]["TL_POS_PROFILE"]
        with self.assertRaisesRegex(RuntimeError, "environment"):
            sequence(meta)

    def test_cap_wires_and_realized_call_budget(self):
        meta = dict(policies={"main": None, "cap500": None, "cap1000": None}, triples=1099)
        records = [dict(order=key, rows=1099, checked_rows=331, checked_blocks=2,
                        full=False, checked_sha256="a"*64,
                        formats=["RDFIDX05", "RDFPOS10" if key == "pos" else "RDFIDX06"])
                   for key in FILES[2:]]
        records[-1]["full_scan"] = dict(frames=5, pos_bytes=700, osp_calls=2, osp_bytes=800, merged=1, gap=0)
        frames = dict(cap500=records, cap1000=deepcopy(records))
        frames["cap1000"][-1]["full_scan"]["osp_calls"] = 5
        validate_frames(frames, meta, 1)
        for key, value in [("frames", 4), ("osp_calls", 3), ("osp_bytes", 0), ("merged", 3), ("gap", 128)]:
            changed = deepcopy(frames)
            changed["cap500"][-1]["full_scan"][key] = value
            with self.assertRaisesRegex(RuntimeError, "full-scan"):
                validate_frames(changed, meta, 1)
        for version in ("RDFPOS08", "RDFPOS09", "RDFIDX06"):
            changed = deepcopy(frames)
            changed["cap1000"][-1]["formats"][1] = version
            with self.assertRaisesRegex(RuntimeError, "layout control"):
                validate_frames(changed, meta, 1)

        meta["policies"]["profile500"] = None
        frames["profile500"] = deepcopy(frames["cap500"])
        validate_frames(frames, meta, 1)
        frames["profile500"][-1]["full_scan"]["osp_bytes"] += 1
        with self.assertRaisesRegex(RuntimeError, "frame audit"):
            validate_frames(frames, meta, 1)

    def test_frame_selection_and_wire_labels(self):
        meta = dict(policies={"main":None, "sliced":None, "coalesced":None}, triples=1099)
        records = [dict(order=key, rows=1099, checked_rows=331, checked_blocks=2,
                        full=False, checked_sha256="a"*64, formats=["RDFIDX05", "RDFPOS08" if key == "pos" else "RDFIDX06"])
                   for key in FILES[2:]]
        frames = dict(sliced=records, coalesced=deepcopy(records))
        validate_frames(frames, meta, 1)
        for field, value in [("checked_blocks", 1), ("checked_rows", 500), ("checked_sha256", "b"*64),
                             ("formats", ["RDFIDX05","RDFIDX05"])]:
            changed = deepcopy(frames)
            changed["coalesced"][-1][field] = value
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
