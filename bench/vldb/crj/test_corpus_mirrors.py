"""Recover known ordinal timing effects and check byte-for-byte subgroup evidence."""
from copy import deepcopy
import csv
from fractions import Fraction
import io
import unittest

import corpus_cohort_pack as panel
import corpus_mirror_design as design
import corpus_mirrors as study
from corpus_pack import RESULTS, digest, encoded


ROOT = RESULTS / "crj-corpus"
ARMS = ("main", "disabled", *study.POLICIES)


def synthetic():
    """Two mirrored blocks. Timing has a known common quadratic and block-specific odd drift."""
    schedule = list(panel.schedule(ARMS, 2))
    keys = ("lead", "second", study.WITNESS, "following", "last")
    groups = {a: [] for a in ARMS}
    effects = {"main": 2, "disabled": 1, "meeting": 0}
    for worker, (block, arm) in enumerate(schedule):
        coordinate = 2 * (worker % 16) - 15
        drift = (coordinate**2 - 1) // 8 + 15 + (1 if block == 0 else -1) * coordinate
        bias = (1 + block) + drift
        duration = 1 << (bias + effects.get(arm, 2))
        start = 1
        for i, k in enumerate(keys):
            capped = k == study.WITNESS and arm != "main"
            status = ("oversized_bytes" if capped else "timeout") if k == study.WITNESS else "ok"
            row = dict(id=k, status=status, start=start, block=block, worker=worker, arm=arm, repeat=0,
                       cgroup={n + "_delta": 0 for n in panel.DELTAS}, wall_ns=duration + 1)
            if not capped:
                row.update(http_ns=duration, cpu_ticks=start + i, hwm_bytes=8000)
            groups[arm].append(row)
            start += int(capped)
    return dict(query_sha256=dict.fromkeys(keys), schedule=schedule, mode="http"), groups


class Mirrors(unittest.TestCase):
    def test_ordinal_curve_is_removed_without_erasing_policy_effect(self):
        manifest, groups = synthetic()
        result, raw = study.timing(manifest, groups, 10**25)
        self.assertEqual(result["excluded"], [study.WITNESS])
        self.assertEqual(result["model"]["meeting"]["weights"], [1, 28])
        cells = result["arms"]["meeting"]["comparisons"]
        for baseline, ratio in (("main", 4_000_000), ("disabled", 2_000_000)):
            for q in result["common"]:
                item = cells[baseline]["by_query"][q]
                self.assertEqual(item["adjusted_ppm"], ratio)
                self.assertNotEqual(item["ordinary_ppm"], ratio)
                self.assertEqual(item["adjusted"], "faster")
        self.assertEqual(result["arms"]["meeting"]["restarts"], 4)
        vs_main = cells["main"]["by_query"]
        self.assertEqual(vs_main["following"]["restart_mismatches"], 4)
        self.assertIsNone(vs_main["following"]["cpu_tick_delta"])
        self.assertEqual(vs_main["last"]["worker_age_mismatches"], 4)
        self.assertEqual(vs_main["last"]["cpu_tick_delta"], 0)
        table = list(csv.DictReader(io.StringIO(raw.decode()), delimiter="\t"))
        self.assertEqual(len(table), 160)
        self.assertEqual([int(r["worker"]) for r in table], [i // 5 for i in range(160)])

    def test_unbalanced_passes_and_missing_slots_fail(self):
        m, g = synthetic()
        for issue in ("mirror", "rotation", "missing", "reordered", "time", "cpu"):
            meta, groups = deepcopy(m), deepcopy(g)
            if issue == "mirror":
                meta["schedule"][0], meta["schedule"][1] = meta["schedule"][1], meta["schedule"][0]
            elif issue == "rotation":
                meta["schedule"][16:] = [(1, a) for _, a in meta["schedule"][:16]]
            elif issue == "missing":
                groups["forward"].pop()
            elif issue == "reordered":
                groups["main"][0], groups["main"][1] = groups["main"][1], groups["main"][0]
            elif issue == "time":
                groups["paired"][0]["http_ns"] = False
            else:
                groups["main"][1]["cpu_ticks"] = 0
            with self.subTest(issue=issue), self.assertRaises(ValueError):
                study.timing(meta, groups, 10**25)

    def test_elapsed_envelope_covers_extreme_overhead_placements(self):
        m, _ = synthetic()
        model = design.design(m["schedule"])
        for ref in ("main", "disabled"):
            for arm in study.POLICIES:
                for adjusted in (True, False):
                    weights = design.coefficients(model, ref, arm, adjusted)
                    starts = {i: i*i + i for i in range(32)}
                    extreme = [sum(c * (starts[i] + 127 * int(i >= pivot)) for i, c in weights.items())
                               for pivot in range(33)]
                    lo, hi = design.elapsed_gap(starts, weights, 127)
                    self.assertTrue(lo <= min(extreme) < lo + 1)
                    self.assertTrue(hi - 1 < max(extreme) <= hi)
                    if adjusted:
                        self.assertEqual(design.elapsed_gap(starts, weights, 0), [0, 0])

    def test_exact_ratio_floor_and_near_tie(self):
        for value in (Fraction(1), Fraction(2, 7), Fraction(13, 2), Fraction(10**22 + 1, 10**22)):
            for degree in (1, 4, 58, 340):
                ratio = design.Ratio(value, degree)
                ppm = ratio.ppm()
                self.assertLessEqual(Fraction(ppm, 10**6)**degree, value)
                self.assertGreater(Fraction(ppm + 1, 10**6)**degree, value)
        tie = design.Ratio(Fraction(10**22 + 1, 10**22), 340)
        self.assertEqual(tie.ppm(), 1_000_000)
        self.assertEqual(tie.direction(), "faster")

    def test_capped_to_large_control_keeps_build_difference(self):
        arms = ("main", *study.POLICIES, "matching")
        answer = {study.WITNESS: [709993, "a" * 64]}
        def table(large):
            cells = {}
            for a in arms if large else ARMS:
                r = dict(batches=[], status="oversized_rows")
                if large:
                    r.update(status="ok", typed=answer[study.WITNESS])
                cells[a] = {study.WITNESS: r}
            return dict(cells=cells, query_sha256=answer, binaries={"main": "a", "release": str(large)})
        result = study.large(table(False), table(True), answer)
        self.assertEqual(result["main"]["transitions"], {"oversized_rows/ok": 1})
        self.assertTrue(result["main"]["same_binary"])
        self.assertFalse(result["meeting"]["same_binary"])
        self.assertIsNone(result["matching"]["same_binary"])
        self.assertEqual(sum(row["hdt_matches"] for row in result.values()), 8)

    def test_real_ledger(self):
        report, tables = study.report(ROOT)
        target = ROOT / "cohorts/mirrors.json"
        if target.exists():
            self.assertEqual(encoded(report), target.read_bytes())
        self.assertEqual(report["pending"], [])
        for mode, cap in (("ids", "oversized_rows"), ("http", "oversized_bytes")):
            large = report["large_cap"][mode]
            self.assertEqual(set(large), {"main", *study.POLICIES, "matching"})
            for arm, details in large.items():
                self.assertEqual(details["hdt_matches"], 10)
                self.assertEqual(details["changed_work"], {})
                rows = details["by_query"]
                self.assertEqual(rows[study.WITNESS]["response_bytes"], 149585107)
                self.assertEqual(sum(r["response_bytes"] for r in rows.values()), 155710041)
                if arm == "matching":
                    self.assertIsNone(details["same_binary"])
                    self.assertEqual(details["transitions"], {})
                    for key, row in rows.items():
                        self.assertEqual(row["factor_records"], 0)
                        self.assertEqual(row["strategies"], ["paired"])
                        self.assertEqual(row["events"], large["paired"]["by_query"][key]["events"])
                else:
                    self.assertEqual(details["same_binary"], arm == "main")
                    old = "timeout" if arm == "main" else cap
                    self.assertEqual(details["transitions"], {"ok/ok": 9, old + "/ok": 1})
        for mode, raw in tables.items():
            self.assertEqual(digest(raw), report["ledger_tsv_sha256"][mode])
            rows = list(csv.DictReader(io.StringIO(raw.decode()), delimiter="\t"))
            self.assertEqual(len(rows), 320)
            for arm, result in report["timing"][mode]["arms"].items():
                arm_rows = [v for v in rows if v["arm"] == arm]
                self.assertEqual(result["wall_ns"], sum(int(v["wall_ns"]) for v in arm_rows))
                self.assertEqual(result["attempts"], 40)


if __name__ == "__main__":
    unittest.main()
