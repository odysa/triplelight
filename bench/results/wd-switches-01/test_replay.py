"""Check the frozen observations, arithmetic, and failure paths offline."""
from collections import Counter
import gzip
import json
from pathlib import Path
import sys
import unittest
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

import records
import replay


class Replay(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = (ROOT / "observations.json.gz").read_bytes()
        cls.cells = records.read(cls.raw)
        cls.stats, cls.markers, cls.pairs, cls.effects = replay.tables(cls.cells)

    def test_projection_and_derived_files(self):
        with self.assertRaisesRegex(ValueError, "digest"):
            records.read(self.raw + b"\0")
        files = replay.render(self.cells)
        replay.update(files)
        with self.assertRaisesRegex(ValueError, "stale file"):
            replay.update({"flow.svg": files["flow.svg"] + " "})
        figure = ET.fromstring(files["flow.svg"])
        self.assertTrue(figure.find("{*}title").text)
        self.assertTrue(figure.find("{*}desc").text)
        self.assertFalse(figure.findall(".//{*}script"))
        self.assertEqual((len(self.stats), len(self.markers), len(self.pairs), len(self.effects)),
                         (32, 30, 28, 132))
        self.assertEqual(len(list(replay.samples(self.cells))), 390)

    def test_preflight_is_separate(self):
        self.assertEqual(set(records.PREFLIGHT) & set(records.CASES), {"multiple_bgps/171"})
        for m, rows, size in (("ids", 9, 0), ("http", 2, 7)):
            r = self.stats[m, "gate"]
            self.assertEqual((r["attempts"], r["matches"], r["memory_limit"],
                              r["oversized_rows"], r["oversized_bytes"], r["restarts"]),
                             (30, 13, 8, rows, size, size))
        self.assertEqual(Counter(self.cells["http", "gate"]["typed_comparison"]),
                         {"agree": 13, "incomplete": 17})

    def test_completions_and_refusals(self):
        for mode, peak in (("ids", 9598648320), ("http", 9604358144)):
            def col(k):
                return [r[k] for (m, a), r in self.stats.items() if m == mode and a != "gate"]

            self.assertEqual([sum(col(k)) for k in ("attempts", "matches", "empty", "memory_limit")],
                             [165, 65, 25, 100])
            self.assertEqual(max(col("worker_peak_bytes")), peak)
            self.assertTrue(all(sum(col(k)) == 0 for k in ("restarts", "max_events", "oom", "oom_kills")))
            for arm, matches, empty, rows in (("P", 0, 0, 0), ("X", 8, 3, 18807), ("X-combined", 9, 4, 18807)):
                r = self.stats[mode, arm]
                self.assertEqual((r["matches"], r["empty"], r["matched_rows"]), (matches, empty, rows))
            refused = set(records.CASES)
            for a in records.policies():
                refused -= replay.matched(self.cells[mode, a])
            self.assertEqual(refused, {"c2rpqs/462", "paths/128"})

    def test_case_level_contrasts(self):
        self.assertFalse(any(row["loss"] for row in self.pairs))
        self.assertTrue(all(sum(row[k] for k in ("gain", "loss", "both", "neither")) == 11
                            for row in self.pairs))
        for mode in records.MODES:
            rows = [row for row in self.effects if row["mode"] == mode]
            self.assertTrue(all(r["alone"] == r["with_others"] and r["difference"] == 0 for r in rows))
            gained = [r for r in rows if r["alone"]]
            self.assertEqual(len({r["case"] for r in gained}), 8)
            self.assertEqual([sum(r["switch"] == key for r in gained) for key in records.SWITCHES],
                             [3, 1, 1, 1, 1, 1])
            extra = [r["gain_cases"] for r in self.pairs if r["mode"] == mode and r["before"] == "X"]
            self.assertEqual(extra, ["multiple_bgps/139"])

    def test_signed_effects_detect_losses_and_interactions(self):
        q = records.CASES[0]
        sets = {a: set() for a in records.policies()}
        sets["P"].add(q)
        sets["X"].add(q)
        row = next(replay.interactions("ids", sets))
        self.assertEqual((row["alone"], row["with_others"], row["difference"]), (-1, 1, 2))
        pair = list(replay.transitions("ids", sets))[2]
        self.assertEqual((pair["loss"], pair["loss_cases"]), (1, q))

    def test_case_level_activation(self):
        for mode in records.MODES:
            rows = [r for r in replay.samples(self.cells) if r["mode"] == mode and r["arm"] != "gate"]
            self.assertEqual(Counter(r["case"] for r in rows if r["plans"] == "none" and r["status"] == "ok"),
                             {"c2rpqs/273": 8, "c2rpqs/6": 8, "c2rpqs/152": 8})
            batches = Counter((r["case"], r["reference"], r["batch_reason"], r["batch_rows"])
                              for r in rows if r["batch_reason"])
            self.assertEqual(batches, {("c2rpqs/176", "match", "fixed", 3033342): 8,
                                       ("c2rpqs/217", "incomplete", "fixed", 11545007): 7,
                                       ("paths/128", "incomplete", "unbound", 1): 15})
            proofs = Counter((r["case"], r["typed_rows"], r["proof"]) for r in rows if r["proof"])
            self.assertEqual(proofs, {("multiple_bgps/171", 0, "empty_star"): 8,
                                      ("multiple_bgps/139", 0, "Exhausted"): 1})

    def test_markers_are_separate_from_settings(self):
        for mode in records.MODES:
            def total(k):
                return sum(r[k] for r in self.markers if r["mode"] == mode)

            self.assertEqual([total(k) for k in ("traces", "no_plan", "matches_no_plan")], [165, 117, 24])
            self.assertEqual([total(k) for k in ("batches", "fixed", "unbound")], [30, 15, 15])
            self.assertTrue(all(total(k) == 0 for k in ("eligible", "fallback", "positive_work",
                                                       "batch_edges", "batch_seeks", "handoffs")))
            self.assertEqual([total(k) for k in ("disjoint_star", "loop_counts", "loop_examined", "loop_bytes")],
                             [8, 1, 2807145, 98328])
            self.assertEqual([total(k) for k in ("loop_hits", "loop_skipped", "loop_seeks")], [0, 0, 0])

    def reject(self, change, message=None):
        # Exercise validation behind the outer digest check with just one perturbation.
        data = json.loads(gzip.decompress(self.raw))
        change(data["sessions"])
        with self.assertRaisesRegex(ValueError, message or ".*"):
            records.validate(data)

    def test_roster_and_policy_drift(self):
        self.reject(lambda s: s.pop())
        self.reject(lambda s: s[2]["samples"].reverse(), "case or worker")
        self.reject(lambda s: s[3]["settings"].update(disjoint="1"), "session schedule")
        self.reject(lambda s: s[2]["samples"][0].update(extra="unlisted"), "unexpected fields")
        self.reject(lambda s: s[2]["before"].__setitem__(0, 1), "page census")

    def test_gate_requires_the_recorded_matches(self):
        def drop_one(sessions):
            row = next(r for r in sessions[0]["samples"] if r["status"] == "ok")
            row.update(status="memory_limit", reference="incomplete")
            for k in ("bytes", "typed_rows", "id_rows"):
                del row[k]

        self.reject(drop_one, "preflight admission")

    def test_grades_and_worker_boundaries(self):
        self.reject(lambda s: s[1]["typed_comparison"].reverse(), "recorded agreement")
        self.reject(lambda s: s[1]["workers"].pop(), "worker roster")
        self.reject(lambda s: s[2]["workers"][0]["final"].update(peak_bytes=0), "worker peak")
        self.reject(lambda s: s[2]["samples"][0].update(reference="match"), "recorded grade")
        self.reject(lambda s: s[3]["samples"][5].update(http_status=500), "HTTP memory status")
        self.reject(lambda s: s[4]["samples"][0].update(typed_rows=1, id_rows=1), "paired row counts")

    def test_trace_integrity(self):
        self.reject(lambda s: s[3]["samples"][3]["trace"]["physical"][0]["counters"].update(loop_examined=0),
                    "loop work")
        self.reject(lambda s: s[3]["samples"][3]["trace"]["physical"].clear(), "proof/plan counts")
        self.reject(lambda s: s[2]["samples"][7]["trace"]["batches"][0].update(edges=1), "edge accounting")
        self.reject(lambda s: s[2]["samples"][0]["trace"]["plans"].update(greedy=1), "unequal diagnostic")


if __name__ == "__main__":
    unittest.main()
