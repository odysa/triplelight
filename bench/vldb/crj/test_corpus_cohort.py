"""Subgroup receipts preserve chronology, every failure, control scope and oracle provenance."""
from copy import deepcopy
import gzip
import json
import unittest

import corpus
import corpus_cohort as cohort
import corpus_cohort_pack as panel
from corpus_pack import RESULTS, digest, encoded, parse, pinned


class Cohorts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = RESULTS / "crj-corpus"
        cls.observer = corpus.load(cls.folder)[0][corpus.OBSERVER]
        cls.tag = "audit-crjmain-crj1-ids"
        cls.control = parse(gzip.decompress((cls.folder / "cohorts" / (cls.tag + ".json.gz")).read_bytes()))

    def test_replay_audits(self):
        result = cohort.report(self.folder)
        self.assertEqual(result["issues"], {})
        self.assertEqual(encoded(result), (self.folder / "cohorts/summary.json").read_bytes())
        for mode in ("ids", "http"):
            outcome = result["campaigns"]["audit-crjmain-crj1-" + mode]
            self.assertEqual(outcome["attempts"], 224)
            self.assertEqual(len(outcome["common_links"]), 9)
            for arm, details in outcome["arms"].items():
                self.assertEqual(details["hdt_matches"], 9)
                self.assertEqual(details["statuses"]["ok"], 14)
                if arm in cohort.POLICIES:
                    self.assertEqual(details["work"]["batches"], 10)
                    self.assertEqual(details["work"]["fallback"], [])
            self.assertEqual(outcome["arms"]["paired"]["work"]["oracle"]["total_opt"], 410929)
            self.assertEqual(outcome["arms"]["meeting"]["work"]["oracle"]["total_opt"], 409593)

    def test_untrusted_text_cannot_enter_public_files(self):
        altered = deepcopy(self.control)
        files = altered["files"]
        first, rest = files["samples.jsonl"].split("\n", 1)
        request = parse(first)
        request["secret"] = "not-a-permitted-statistic"
        files["samples.jsonl"] = json.dumps(request) + "\n" + rest
        footer = parse(files["complete.json"])
        footer["digests"]["samples.jsonl"] = digest(files["samples.jsonl"].encode())
        files["complete.json"] = encoded(footer).decode()
        with self.assertRaisesRegex(ValueError, "unsafe sample"):
            panel.validate(altered, self.tag, self.observer)

    def test_worker_accounting_and_log_drift(self):
        for name in ("cgroups.jsonl", "events-2.jsonl", "samples.jsonl"):
            altered = deepcopy(self.control)
            altered["files"][name] = ""
            with self.assertRaisesRegex(ValueError, "changed file"):
                panel.validate(altered, self.tag, self.observer)
        altered = deepcopy(self.control)
        altered["trial_boot_sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "trial boot"):
            panel.validate(altered, self.tag, self.observer)

    def test_oracle_attribution_requires_every_shape_and_event_count(self):
        _, groups, _ = panel.validate(self.control, self.tag, self.observer)
        proof = pinned(cohort.PREFIXES, cohort.PREFIXES_HASH)["policies"]
        records = groups["meeting"]
        observation = self.observer["observations"]
        batch = next(b for r in records for b in r["batches"] if b["eligible"])
        batch["events"] += 2
        report = cohort.summarize_work("meeting", records, observation, proof)
        self.assertFalse(report["oracle"]["complete"])
        self.assertIsNone(report["oracle"]["aggregate_ratio"])
        batch["events"] -= 2
        batch["pairs"] += 1
        report = cohort.summarize_work("meeting", records, observation, proof)
        self.assertEqual(len(report["changed_shapes"]), 1)
        self.assertFalse(report["oracle"]["complete"])
        batch["events"] -= 1
        with self.assertRaisesRegex(ValueError, "unfinished round"):
            panel.check_batch(batch, "meeting")

    def test_schedules_and_limits(self):
        for tag, (phase, _) in panel.TAGS.items():
            keys, settings = panel.contract(tag, self.observer)
            self.assertEqual(len(keys), 28 if phase == "audit" else 10)
            self.assertEqual(settings["max_rows"], 1_000_000 if phase == "answers" else 100_000)
            self.assertEqual(settings["max_bytes"], (512 if phase == "answers" else 32) << 20)
            if phase == "timing":
                self.assertEqual(len(settings["schedule"]), 32)
                for block in (0, 1):
                    arms = [a for n, a in settings["schedule"] if n == block]
                    self.assertEqual(arms, arms[::-1])
                    self.assertEqual(len(set(arms)), 8)
            else:
                self.assertEqual(len(settings["schedule"]), 8)
        keys, expected = panel.contract(self.tag, self.observer)
        meta = parse(self.control["files"]["manifest.json"])
        meta["query_sha256"][keys[0]] = "0" * 64
        with self.assertRaisesRegex(ValueError, "query digests"):
            panel.manifest(meta, keys, expected)

    def test_block_pairing_requires_complete_policy_intersection(self):
        def arm(ns, fail):
            return [dict(id=k, block=i, repeat=0, status="timeout" if fail and k == "x" and i == 1 else "ok",
                         ids_ns=ns, wall_ns=ns + 3)
                    for i in (0, 1) for k in ("x", "y") for _ in (0, 1)]
        data = dict(main=arm(10, False), paired=arm(5, True), reverse=arm(20, False))
        result = cohort.timed(data, "ids", ["x", "y"])
        self.assertEqual(result["common"], ["y"])
        self.assertEqual(result["excluded"], ["x"])
        self.assertEqual(result["arms"]["paired"]["paired_geometric_mean_by_block"], [2, 2])
        self.assertEqual(result["arms"]["reverse"]["losses"], ["y"])
        self.assertEqual(result["arms"]["main"]["typed_clock"]["n"], 4)


if __name__ == "__main__":
    unittest.main()
