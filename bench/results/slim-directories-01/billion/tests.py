#!/usr/bin/env python3
"""Public arithmetic and mutation tests. Read-only, no native programs."""
from copy import deepcopy
import lzma
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import replay as r


class Receipts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.stock = r.load(r.REC / "reference.json")
        cls.record = r.load(r.REC / "run.json")
        cls.inv = r.load(r.REC / "reconstruction.json")
        cls.snap = cls.inv["snapshot"]
        cls.summary = r.analyze()
        with lzma.open(r.REC / "build.samples.jsonl.xz", "rb") as f:
            cls.example = r.parse(f.readline())

    def test_replay(self):
        self.assertEqual(self.summary, r.load(r.HERE / "summary.json"))
        self.assertEqual(self.summary["build"]["samples"], 19625)
        self.assertEqual(self.summary["verify"]["samples"], 3167)
        self.assertEqual(self.summary["verify"]["unlinked_samples"], 2334)
        self.assertEqual(self.summary["build"]["vanished"], 4)

    def test_six_file_derivation(self):
        compact = self.inv["snapshot"]["files"]
        saved = {k: self.stock["verified_bytes"][k] - x["logical_B"] for k, x in compact.items()}
        self.assertEqual(saved, {"MANIFEST": 0, "dictionary.unified": 0, "spo": 93_038_248,
                                 "pso": 93_038_248, "osp": 93_038_248, "pos": 106_142_158})
        self.assertEqual(sum(saved.values()), self.summary["layout"]["net_saved_B"])
        self.assertEqual(sum(x["allocated_B"] for x in compact.values()), 26_066_374_656)
        self.assertEqual(self.summary["layout"]["partial_rows"], 54)

    def test_all_digest_positions(self):
        for k in r.MEMBERS:
            for target in ("sha256", "recovered_sha256"):
                bad = deepcopy(self.inv)
                bad["files"][k][target] = "0" * 64
                with self.subTest(k=k, target=target), self.assertRaises(ValueError):
                    r.layout(self.stock, bad)

    def test_manifest_identity(self):
        for name in r.ORDERS:
            bad = deepcopy(self.inv)
            bad["files"][name]["recovered_identity"] = "0" * 64
            with self.assertRaisesRegex(ValueError, "old manifest"):
                r.layout(self.stock, bad)
            bad = deepcopy(self.inv)
            bad["snapshot"]["files"][name]["identity"] = "0" * 64
            with self.assertRaisesRegex(ValueError, "native manifest"):
                r.layout(self.stock, bad)

    def test_invalid_pos_witnesses(self):
        for k in ("repeats", "runs", "endpoint_checks", "witnessed_rows", "min_witnessed_posting"):
            bad = deepcopy(self.inv)
            bad["files"]["pos"][k] += 1
            with self.subTest(field=k), self.assertRaises(ValueError):
                r.layout(self.stock, bad)

    def test_forged_byte_accounting(self):
        for k in ("directory_B", "payload_B", "logical_B", "allocated_B", "frames"):
            bad = deepcopy(self.inv)
            bad["snapshot"]["files"]["spo"][k] += 1
            with self.subTest(field=k), self.assertRaises(ValueError):
                r.layout(self.stock, bad)
        bad = deepcopy(self.inv)
        bad["directory"]["offset_cost_B"] = 0
        with self.assertRaisesRegex(ValueError, "ablation"):
            r.layout(self.stock, bad)

    def test_wrong_reference(self):
        for k in ("hdt_sha256", "mapping_sha256", "triples", "variant"):
            bad = deepcopy(self.stock)
            bad["protocol"][k] = None
            with self.subTest(field=k), self.assertRaisesRegex(ValueError, "historical graph"):
                r.layout(bad, self.inv)
        bad = deepcopy(self.stock)
        bad["store"]["osp"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "stock sizes or digests"):
            r.layout(bad, self.inv)

    def test_rejected_reconstruction(self):
        with self.assertRaisesRegex(ValueError, "failed"):
            r.layout(self.stock, dict(self.inv, ok=False, mismatches=["pos"]))

    def test_coverage_and_trial_identity(self):
        for k in ("same_boot", "triples_per_s", "mode", "source_policy"):
            with self.subTest(field=k), self.assertRaises(ValueError):
                r.check_run(dict(self.record, **{k: None}), self.snap)
        for k, value in (("trial_sha256", "0" * 64), ("snapshot_sha256", "0" * 64)):
            bad = deepcopy(self.record)
            bad["verify"][k] = value
            with self.assertRaises(ValueError):
                r.check_run(bad, self.snap)
        bad = deepcopy(self.record)
        bad["verify"]["process"]["start_ns"] = 0
        with self.assertRaisesRegex(ValueError, "overlap"):
            r.check_run(bad, self.snap)

    def test_failed_and_unverified_stages(self):
        for kind in r.BINARIES:
            for k, value in (("signals", ["SIGTERM"]), ("ok", False), ("reason", "timeout"),
                             ("binary_sha256", "0" * 64), ("free_at_start_B", 0), ("rayon_threads", 8)):
                with self.subTest(stage=kind, field=k), self.assertRaises(ValueError):
                    r.stage(kind, dict(self.record[kind], **{k: value}), self.snap)
            bad = deepcopy(self.record)
            bad["exits"][kind][0] = 1
            with self.assertRaisesRegex(ValueError, "wrapper failure"):
                r.check_run(bad, self.snap)

    def test_guard_cpu_and_wall(self):
        for k, value in (("rc", 1), ("user_s", 0), ("wall_ns", 1), ("out_block_B", 1),
                         ("peak_rss_B", 0), ("min_free_B", 0)):
            bad = deepcopy(self.record["build"])
            bad["process"][k] = value
            with self.subTest(field=k), self.assertRaises(ValueError):
                r.stage("build", bad, self.snap)
        bad = deepcopy(self.record["verify"])
        bad["process"]["guard"]["reason"] = "timeout"
        with self.assertRaisesRegex(ValueError, "watchdog"):
            r.stage("verify", bad, self.snap)

    def test_cgroup_pressure(self):
        for key in ("oom", "oom_kill", "max"):
            bad = deepcopy(self.record["build"])
            bad["after"]["memory.events"][key] += 1
            with self.assertRaisesRegex(ValueError, "pressure"):
                r.stage("build", bad, self.snap)
        bad = deepcopy(self.record["verify"])
        bad["after"]["memory.swap.max"] = 1
        with self.assertRaisesRegex(ValueError, "bounds"):
            r.stage("verify", bad, self.snap)

    def test_sample_mutations(self):
        for k, value in (("total_logical_B", 1), ("named_allocated_B", 512), ("at_ns", -1),
                         ("vanished", False), ("fd_scan", False), ("rss_B", None),
                         ("useful_logical_B", {"unrecognized": 10})):
            with self.subTest(field=k), self.assertRaises(ValueError):
                r.validate_sample(dict(self.example, **{k: value}))

    def test_peak_and_gap_coverage(self):
        original = self.record["verify"]["process"]
        for key in ("samples", "vanished", "fd_unavailable", "max_gap_ns"):
            with self.subTest(field=key), self.assertRaisesRegex(ValueError, "sample ledger"):
                r.timeline("verify", dict(original, **{key: original[key] + 1}))
        bad = deepcopy(original)
        bad["peaks"]["scratch_logical_B"] = 0
        with self.assertRaisesRegex(ValueError, "sampled peaks"):
            r.timeline("verify", bad)

    def test_distinct_peak_instants(self):
        high = self.summary["build"]["peak_examples"]
        self.assertEqual(high["scratch_allocated_B"]["sample"], 3382)
        self.assertEqual(high["total_allocated_B"]["sample"], 19580)
        self.assertEqual(high["scratch_allocated_B"]["output_allocated_B"], 0)
        self.assertLess(high["total_allocated_B"]["scratch_allocated_B"],
                        high["scratch_allocated_B"]["scratch_allocated_B"])

    def test_prior_incomplete_attempt(self):
        archive = r.load(r.KIT / "archive.json")
        self.assertEqual(archive["prior_import_rc"], 0)
        self.assertFalse(archive["prior_receipt_complete"])
        self.assertIn("missing build process IO", archive["prior_failure"])


if __name__ == "__main__":
    unittest.main()
