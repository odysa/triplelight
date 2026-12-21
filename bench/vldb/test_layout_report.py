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
from layout_trials import EXECUTABLES, FILES, NAMES, controls, formats, logical_pos, parity, schedule, settings
from worker import worker_env


class LayoutReceipt(unittest.TestCase):
    def setUp(self):
        names = ["main", "control", "shared"]
        order = [list(item) for item in schedule(names, 1)]
        self.meta = dict(policies={name: list(NAMES[name]) for name in names},
                         releases={name: dict.fromkeys(EXECUTABLES, ("a" if name == "main" else "b")*64) for name in names}, builds=order,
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
                        self.assertEqual(worker.get("TL_POS_CALLS_PER_K"),
                                         settings(name)[stage].get("TL_POS_CALLS_PER_K"))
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

    def test_cap_controls_are_persisted_and_not_inherited(self):
        names = ["main", "adaptive", "direct_coalesced", "cap500", "cap1000"]
        meta = dict(policies={name: list(NAMES[name]) for name in names},
                    releases={name: dict.fromkeys(EXECUTABLES, "f"*64) for name in names},
                    settings={name: settings(name) for name in names},
                    builds=[list(item) for item in schedule(names, 1)],
                    query_blocks=0, runs=1, triples=65537)
        self.assertEqual(sequence(meta), names)
        for arm, cap in (("cap500", "500"), ("cap1000", "1000")):
            self.assertEqual(NAMES[arm], ("cap", "cap", "all"))
            self.assertEqual(settings(arm), dict(build={"TL_POS_CALLS_PER_K": cap,
                                                        "TL_POS_READS_PER_K": "1000", "TL_FAST_V5": "0"},
                                                 query={"TL_FAST_V5": "0"}))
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
                    releases={name: dict.fromkeys(EXECUTABLES, "f"*64) for name in names},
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
        swapped = deepcopy(meta)
        for arm in ("profile500", "profile1000"):
            swapped["releases"][arm]["wdbench-ids"] = "a"*64
        with self.assertRaisesRegex(RuntimeError, "identical executables"):
            sequence(swapped)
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
        for key, value in [("frames", 4), ("merged", True), ("pos_bytes", 1), ("osp_calls", 3), ("osp_bytes", 0), ("merged", 3), ("gap", 128)]:
            changed = deepcopy(frames)
            changed["cap500"][-1]["full_scan"][key] = value
            with self.assertRaisesRegex(RuntimeError, "full-scan"):
                validate_frames(changed, meta, 1)
        changed = deepcopy(frames)
        changed["cap500"][0]["full_scan"] = changed["cap500"][-1]["full_scan"]
        with self.assertRaisesRegex(RuntimeError, "unexpected full-scan"):
            validate_frames(changed, meta, 1)
        for version in ("RDFPOS08", "RDFPOS09", "RDFIDX06"):
            changed = deepcopy(frames)
            changed["cap1000"][-1]["formats"][1] = version
            with self.assertRaisesRegex(RuntimeError, "layout control"):
                validate_frames(changed, meta, 1)

        for arm, merged, gap in [("direct", 0, 0), ("direct_coalesced", 1, 128)]:
            meta["policies"][arm] = None
            frames[arm] = deepcopy(records)
            frames[arm][-1]["formats"][1] = "RDFPOS08"
            frames[arm][-1]["full_scan"].update(osp_calls=7-merged, merged=merged, gap=gap, osp_bytes=800+gap)
        validate_frames(frames, meta, 1)
        for key in ("osp_bytes", "osp_calls", "pos_bytes"):
            changed = deepcopy(frames)
            changed["direct_coalesced"][-1]["full_scan"][key] += 1
            with self.assertRaisesRegex(RuntimeError, "inconsistent coalesced"):
                validate_frames(changed, meta, 1)
        meta["policies"]["profile500"] = None
        frames["profile500"] = deepcopy(frames["cap500"])
        validate_frames(frames, meta, 1)
        frames["profile500"][-1]["full_scan"]["osp_bytes"] += 1
        with self.assertRaisesRegex(RuntimeError, "frame audit"):
            validate_frames(frames, meta, 1)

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

    def test_layout_controls_do_not_cross_workers(self):
        with patch.dict(os.environ, {"TL_POS_GROUP_KIB":"3", "TL_PACKED_TAIL":"full", "TL_CRJ":"paired"}):
            with controls("off", "off", ".", settings("coalesced")["query"]):
                self.assertEqual(os.environ["TL_POS_COALESCE_BYTES"], "128")
                for key in ("TL_POS_GROUP_KIB", "TL_PACKED_TAIL", "TL_CRJ"):
                    self.assertNotIn(key, os.environ)
            self.assertEqual(os.environ["TL_POS_GROUP_KIB"], "3")
        with self.assertRaisesRegex(RuntimeError, "byte-equivalent"):
            parity({"sliced":{"pos":"original"}}, "direct", {"pos":"changed"})

    def test_grouping_preserves_the_complete_logical_directory_and_all_payloads(self):
        from test_verify_frames import write_index
        with TemporaryDirectory() as work:
            path = Path(work) / "pos"
            a = (0, (1, 2, 3), b"x" * 27)
            b = (1, (2, 3, 4), b"y" * 27)
            write_index(path, b"RDFPOS06", 512, [a, b])
            before = path.read_bytes()
            key = logical_pos(path)
            write_index(path, b"RDFPOS06", 512, [b, a])
            self.assertNotEqual(before, path.read_bytes())
            self.assertEqual(key, logical_pos(path))
            plain = deepcopy(self.ledger[0]["files"])
            plain["pos"]["logical_sha256"] = key
            grouped = deepcopy(plain)
            grouped["pos"]["sha256"] = "b" * 64
            grouped["MANIFEST"]["sha256"] = "c" * 64
            parity({"unbuffered":plain}, "buffered", grouped)
            for mutation in [(0, (1, 2, 3), b"z" * 27), (0, (1, 2, 4), b"x" * 27)]:
                write_index(path, b"RDFPOS06", 512, [b, mutation])
                changed = deepcopy(grouped)
                changed["pos"]["logical_sha256"] = logical_pos(path)
                with self.assertRaisesRegex(RuntimeError, "logical frame"):
                    parity({"unbuffered":plain}, "buffered", changed)
            del grouped["pos"]["logical_sha256"]
            with self.assertRaisesRegex(RuntimeError, "logical frame"):
                parity({"unbuffered":plain}, "buffered", grouped)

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
        self.meta["releases"]["control"] = dict.fromkeys(EXECUTABLES, "c"*64)
        with self.assertRaisesRegex(RuntimeError, "substitution"):
            self.run_check()
        self.meta["releases"]["control"] = self.meta["releases"]["shared"]
        self.ledger[1]["files"]["pos"]["sha256"] = "c" * 64
        with self.assertRaisesRegex(RuntimeError, "lossless"):
            self.run_check()

    def test_legacy_switch_keeps_frame_and_environment_controls(self):
        names = ["main", "adaptive", "coalesced"]
        meta = dict(self.meta, policies={a: list(NAMES[a]) for a in names},
                    settings={a: settings(a) for a in names}, builds=[list(i) for i in schedule(names, 1)],
                    releases={a: dict.fromkeys(EXECUTABLES, "d"*64) for a in names},
                    frame_windows=1024)
        self.assertEqual(sequence(meta), names)
        with self.assertRaisesRegex(RuntimeError, "environment"):
            sequence(meta, pre_gate=True)
        for stages in meta["settings"].values():
            for stage in stages.values():
                del stage["TL_FAST_V5"]
        self.assertEqual(sequence(meta, pre_gate=True), names)
        with self.assertRaisesRegex(RuntimeError, "environment"):
            sequence(meta)
        with self.assertRaisesRegex(RuntimeError, "pre-gate"):
            sequence(dict(meta, frame_windows=0), pre_gate=True)
        meta["settings"]["coalesced"]["query"]["TL_POS_COALESCE_BYTES"] = "0"
        with self.assertRaisesRegex(RuntimeError, "environment"):
            sequence(meta, pre_gate=True)

    def test_compressed_stream_keeps_the_original_seal(self):
        import gzip
        from layout_report import samples
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            stream = b"record"
            (root / "samples.jsonl.gz").write_bytes(gzip.compress(stream))
            self.assertEqual(samples(root), stream)
            (root / "samples.jsonl").write_bytes(stream)
            with self.assertRaisesRegex(RuntimeError, "ambiguous"):
                samples(root)

    def test_reference_uses_typed_columns_including_duplicates(self):
        from layout_oracle import iri, number, signature, single
        from run_queries import canonical
        body = dict(head={"vars": ["item", "cost"]}, results={"bindings": [
            {"item": {"type": "uri", "value": "urn:a"},
             "cost": {"type": "literal", "datatype": "http://www.w3.org/2001/XMLSchema#float", "value": "2.0"}}
            for _ in range(2)]})
        key = signature(["cost", "item"], [[single(2), iri("urn:a")]] * 2)
        self.assertEqual(canonical(json.dumps(body).encode(), True), key)
        self.assertNotEqual(key, signature(["cost", "item"], [[number("decimal", "2.0"), iri("urn:a")]] * 2))

    def test_two_launch_win_requires_strict_progress_in_every_position(self):
        from layout_study import controls
        build = {"main": {"store_bytes": 10}, "other": {"store_bytes": 7}}
        measurements = {"main": {"service": [3, 5]}, "other": {"service": [2, 5]}}
        self.assertFalse(controls(build, measurements)["other"]["improves_every_pair"])
        measurements["other"]["service"][1] = 6
        row = controls(build, measurements)["other"]
        self.assertFalse(row["improves_every_pair"])
        self.assertEqual(row["metrics"]["service"]["paired_deltas"], [-1, 1])
        measurements["other"]["service"][1] = 4
        self.assertTrue(controls(build, measurements)["other"]["improves_every_pair"])

    def test_per_query_disagreement_is_visible_even_when_a_panel_gets_faster(self):
        from layout_study import case_effects
        before = dict(a=[5000000, 5000000], b=[5000000, 5000000], c=[5000000, 5000000])
        after = dict(a=[1000000, 1000000], b=[6000000, 6000000], c=[2000000, 5500000])
        self.assertEqual(case_effects(before, after), dict(
            wins=1, losses=1, mixed_or_tied=1, delta_ms=dict(a=[-4, -4], b=[1, 1], c=[-3, 0.5])))
        del after["c"]
        with self.assertRaisesRegex(RuntimeError, "different paired"):
            case_effects(before, after)

    def test_replicated_limit_separation_exceeds_both_same_store_spreads(self):
        from layout_study import separate_caps
        lo = [100, 101, 101, 102]
        hi = [105, 106, 106, 107]
        self.assertEqual(separate_caps(lo, hi)["result"], "slower")
        self.assertEqual(separate_caps(hi, lo)["result"], "faster")
        for shifted in ([104, 105, 105, 106], [100, 120, 121, 122], [105, 106, 106, 108]):
            self.assertEqual(separate_caps(lo, shifted)["result"], "unresolved")
        with self.assertRaisesRegex(RuntimeError, "four launches"):
            separate_caps(lo, hi[:-1])

    def test_exact_lane_overlap_resists_double_counting(self):
        from layout_study import lane_savings
        sizes = dict(main=100, packing_control=100, packing=100, gap=70,
                     dictionary=50, adaptive=40, combined=40)
        data = [dict(kind="build", arm=arm,
                     files={name: dict(bytes=size if name in FILES[2:] else 10) for name in FILES})
                for arm, size in sizes.items()]
        data[-1]["files"]["pos"]["bytes"] = 25
        self.assertEqual(lane_savings(data)["pos"], dict(
            v5_bytes=100, gap=30, dictionary=50, adaptive=60, overlap=20, extra_shared=15))
        for wrong in (10, 60):
            data[-2]["files"]["pos"]["bytes"] = wrong
            with self.assertRaisesRegex(RuntimeError, "inconsistent lane"):
                lane_savings(data)
        data[-2]["files"]["pos"]["bytes"] = 40
        data[2]["files"]["pos"]["bytes"] = 99
        with self.assertRaisesRegex(RuntimeError, "V5 file drift"):
            lane_savings(data)

    def test_changed_seal(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "complete.json").write_text(json.dumps({"samples.jsonl": "x", "setup.json": "y"}))
            (root / "samples.jsonl").write_text("changed")
            with self.assertRaisesRegex(RuntimeError, "changed"):
                report(root)


if __name__ == "__main__":
    unittest.main()
