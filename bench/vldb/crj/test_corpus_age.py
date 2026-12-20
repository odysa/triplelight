"""Worker-age controls distinguish first exposure, process history and repeated requests."""
from copy import deepcopy
import gzip
import unittest

import corpus
import corpus_age as age
import corpus_cohort_pack as panel
from corpus_pack import LINKS, LINKS_HASH, RESULTS, digest, encoded, parse, pinned


def synthetic_phase():
    result = {}
    for phase, values in ((age.ORIGINAL, [105, 103, 124]),
                          (age.FRESH, [130, 135, 120]), (age.AGED, [100, 104, 90])):
        rows = {}
        for arm, base in zip(("main", "disabled", "meeting"), values):
            fresh = phase == age.FRESH or (phase == age.ORIGINAL and arm == "meeting")
            passes = [[dict(slot=(1 if fresh else 4) + i, usable=True, meter_ns=base + p - i)
                       for i in range(1 if phase == age.ORIGINAL else 3)] for p in range(4)]
            rows[arm] = dict(target=passes)
        result[phase] = rows
    return result


class WorkerAge(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = RESULTS / "crj-corpus"
        cls.observer = corpus.load(cls.folder)[0][corpus.OBSERVER]
        cls.reference = pinned(LINKS, LINKS_HASH)
        cls.source = parse(gzip.decompress((cls.folder / "cohorts/timing-crjmain-crj1-http.json.gz").read_bytes()))

    def test_age_contract_matches_compact_driver_without_relaxing_query_identity(self):
        for tag, (phase, mode) in panel.AGE_TAGS.items():
            keys, settings = panel.contract(tag, self.observer)
            expected = b'["c2rpqs/124"]' if phase == age.FRESH else b'["c2rpqs/234","c2rpqs/124"]'
            self.assertEqual(settings["dataset"]["cohort_sha256"], digest(expected + b"\n"))
            self.assertEqual((settings["mode"], settings["runs"], settings["warmups"]), (mode, 3, 0))
            queries = {k: self.reference["query_sha256"][k] for k in keys}
            m = dict(settings, query_sha256=queries, timestamp="2026-01-01T00:00:00Z", boot_sha256="0"*64)
            panel.manifest(m, keys, settings)
            m["query_sha256"][age.TARGET] = "0"*64
            with self.assertRaisesRegex(ValueError, "active query hashes"):
                panel.manifest(m, keys, settings)

    def test_age_vs_identical_query_and_decomposition(self):
        phase = synthetic_phase()
        result = age.compare(phase)["meeting"]
        cells = result["versus"]["main"]
        for key, value in (("original", 19), ("fresh", -10), ("aged", -10),
                           ("generation_matched", 20), ("residual", -1), ("interaction", 0)):
            self.assertEqual(cells[key]["passes_ns"], [value]*4)
        self.assertEqual(result["fresh_minus_aged"]["paired_sum_ns"], 120)
        self.assertEqual(result["repeated_minus_first"][age.FRESH][1]["paired_sum_ns"], -8)
        # A missing fresh-control pair does not invalidate the independently observed aged pairs.
        phase[age.FRESH]["main"]["target"][1][0]["usable"] = False
        cells = age.compare(phase)["meeting"]["versus"]["main"]
        self.assertEqual(cells["fresh"]["paired"], 3)
        self.assertEqual(cells["generation_matched"]["paired"], 4)
        self.assertEqual(cells["interaction"]["passes_ns"], [0, None, 0, 0])

    def test_wrong_or_incomplete_prefix_cannot_be_pooled(self):
        keys = [age.PRIME, age.TARGET]
        refs = self.reference["answers"]
        rows = [dict(id=k, start=1, repeat=i, status="ok", typed=refs[k], ids_ns=10)
                for k in keys for i in range(3)]
        def check(records):
            return age.launch(records, keys, 3, "ids", refs, False)

        self.assertEqual([r["slot"] for r in check(rows)], [4, 5, 6])
        for defect in ("order", "answer", "repeat", "restart"):
            altered = deepcopy(rows)
            if defect == "order":
                altered.reverse()
            elif defect == "answer":
                altered[0]["typed"] = refs[age.TARGET]
            elif defect == "repeat":
                altered[0]["repeat"] = 1
            else:
                altered[-1]["start"] = 2
            with self.subTest(defect=defect), self.assertRaises(ValueError):
                check(altered)
        rows[1].update(status="timeout")
        self.assertTrue(all(not r["usable"] for r in check(rows)))
        rows[1].update(status="client_timeout", aborted=True)
        for r in rows[2:]:
            r["start"] = 2
        self.assertEqual([r["slot"] for r in check(rows)], [2, 3, 4])
        self.assertTrue(all(not r["usable"] for r in check(rows)))

    def test_abort_midway_through_repeated_calls_checks_every_segment(self):
        meta = parse(self.source["files"]["manifest.json"])
        meta["schedule"] = [[0, "main"]]
        leaves = [parse(line) for line in self.source["files"]["cgroups.jsonl"].splitlines()]
        first = next(i for i, leaf in enumerate(leaves) if leaf["reason"] == "oversized_bytes")
        ends = leaves[first:first+2]
        rows = [dict(id=age.TARGET, repeat=i, status="oversized_bytes" if i == 0 else "ok",
                     aborted=i == 0, start=1 if i == 0 else 2,
                     cgroup=dict(peak_bytes=ends[int(i > 0)]["ready"]["peak_bytes"], oom_kill_delta=0))
                for i in range(3)]
        parts = panel.workers(meta, {0: rows}, ends)["main"]
        self.assertEqual([p["last"] for p in parts], [(age.TARGET, 0), (age.TARGET, 2)])
        rows[-1]["repeat"] = 1
        with self.assertRaisesRegex(ValueError, "repeated slot"):
            panel.workers(meta, {0: rows}, ends)

    def test_anchor_history_and_public_replay(self):
        result = age.report(self.folder)
        for tag, (_, mode) in age.ANCHORS.items():
            arms = result["campaigns"][tag]["arms"]
            for a, stats in arms.items():
                fresh = mode == "http" and a not in ("main", "disabled")
                for launch in stats["target"]:
                    self.assertEqual(len(launch), 1)
                    self.assertEqual(launch[0]["slot"], 1 if fresh else 7)
                    self.assertEqual(launch[0]["start"], 2 if fresh else 1)
        report = self.folder / "worker-age/summary.json"
        if report.exists():
            self.assertEqual(encoded(result), report.read_bytes())
            self.assertEqual(result["pending"], [])
            for tag, (design, _) in panel.AGE_TAGS.items():
                group = result["campaigns"][tag]
                self.assertEqual(group["attempts"], 96 if design == age.FRESH else 192)
                self.assertEqual(group["hdt_matches"], group["attempts"])
                self.assertEqual(group["first_target_clock"]["n"], 32)
                start = 1 if design == age.FRESH else 4
                for arm in group["arms"].values():
                    self.assertEqual(arm["starts"], 4)
                    for cells in arm["target"]:
                        self.assertEqual([r["slot"] for r in cells], list(range(start, start + 3)))


if __name__ == "__main__":
    unittest.main()
