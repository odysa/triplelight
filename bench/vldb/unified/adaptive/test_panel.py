"""Regression tests for the immutable observations and replay logic."""
import json
import tempfile
import unittest
from pathlib import Path

import panel
import band_census
import stream_panel
import disk_panel

ROOT = Path(__file__).resolve().parent / "evidence"


class Ledger(unittest.TestCase):
    def test_all_disk_scans_match_raw_sort_and_overlap_forecasts(self):
        runs = list(disk_panel.replay(ROOT / "disk-v15.jsonl"))
        self.assertEqual(sum(r["n"] for r in runs), 108)
        for row in runs:
            self.assertTrue(row["oracle"])
            if row["permutation"] in ("pos", "osp", "ops"):
                self.assertEqual(row["file_read_bytes"], row["maximum"])
            if row["permutation"] == "spo" or row["batch"] == 4096:
                self.assertEqual(row["file_bytes"], row["file_read_bytes"])
            if row["permutation"] == "sop" and row["case"] == "wide":
                self.assertEqual(row["overlapping"], 0)
                self.assertEqual(row["interval_upper"], row["file_bytes"])
        large = disk_panel.dimensions(100_000_000,65536,4096)
        self.assertEqual(large["windows"], 1526)
        self.assertEqual(large["directory_bytes"], 87028)
        self.assertEqual(large["pending_bytes"], 150011904)

    def test_endpoint_projection_delays_each_live_endpoint_exactly_once(self):
        reports = panel.replay(ROOT / "endpoint-v14.jsonl")
        self.assertEqual(sum(r["n"] for r in reports), 72)
        cases = {(r["data"], r["arm"]): r["operations"] for r in reports}
        for data, live in zip(("ontology", "citations", "random", "repeated", "hubs", "dense"),
                              (0, 776, 0, 64, 1088, 32000), strict=True):
            for op in ("degree", "weight"):
                self.assertEqual(cases[data, "weight_lazy"][op]["weight_calls"], live)
                self.assertEqual(cases[data, "weight_delay"][op]["weight_calls"], live)
                self.assertGreaterEqual(cases[data, "weight_cross"][op]["weight_calls"], live)
                self.assertEqual(cases[data, "weight_cross"][op]["weight_calls"],
                                 cases[data, "weight_reverse"][op]["weight_calls"])
        self.assertEqual(cases["citations", "weight_lazy"]["weight"]["buffered"], 9813)
        self.assertGreater(cases["dense", "weight_lazy"]["degree"]["bytes"],
                           cases["dense", "weight_cross"]["degree"]["bytes"])

    def test_per_endpoint_multiplicity_and_weight_plane_overhead(self):
        reports = panel.replay(ROOT / "weights-v13.jsonl")
        self.assertEqual(sum(r["n"] for r in reports), 48)
        cases = {(r["data"], r["arm"]): r for r in reports}
        for data in ("ontology", "citations", *panel.GENERATED):
            direct = cases[data, "weight_cross"]
            self.assertEqual(direct["bytes"], cases[data, "weight_reverse"]["bytes"])
            for op in direct["operations"].values():
                self.assertEqual(op["decoded"] + op["sorted"], 0)
        sums = cases["citations", "weight_cross"]["operations"]
        self.assertEqual(sums["weight"]["buffered"], 32278)
        self.assertEqual(sums["degree"]["buffered"], 11472)
        self.assertEqual(sums["degree"]["bytes"], 13926240)

    def test_selected_rectangle_costs_and_inverse_controls(self):
        runs = panel.replay(ROOT / "rectangles-v12.jsonl")
        self.assertEqual(sum(r["n"] for r in runs), 108)
        cases = {(r["data"], r["arm"]): r for r in runs}
        for name in ("ontology", "citations", *panel.GENERATED):
            for prefix in ("sum_", "sum_10_"):
                fold, reverse, cross = [cases[name, prefix + arm] for arm in ("fold", "reverse", "cross")]
                self.assertEqual(fold["bytes"], reverse["bytes"])
                self.assertEqual(fold["bytes"], cross["bytes"])
                if name == "hubs":
                    self.assertEqual(fold["operations"]["sum"]["bytes"], cross["operations"]["sum"]["bytes"])
        self.assertEqual(cases["citations", "sum_cross"]["operations"]["sum"]["buffered"], 7190)
        self.assertEqual(cases["citations", "sum_cross"]["operations"]["sum"]["bytes"], 2617877)
        self.assertEqual(cases["dense", "sum_cross"]["operations"]["sum"]["bytes"], 2785448)

    def test_shared_counts_require_local_witnesses(self):
        reports = panel.replay(ROOT / "factors-v11.jsonl")
        self.assertEqual(sum(r["n"] for r in reports), 96)
        cases = {(r["data"], r["arm"]): r for r in reports}
        for name in ("ontology", "citations", *panel.GENERATED):
            for prefix in ("sum_", "sum_10_"):
                base, stream, fold = [cases[name, prefix + arm] for arm in ("pair", "stream", "fold")]
                self.assertEqual(base["bytes"], stream["bytes"])
                self.assertEqual(base["bytes"], fold["bytes"])
                self.assertEqual(base["operations"]["sum"]["bytes"], stream["operations"]["sum"]["bytes"])
                self.assertLessEqual(fold["operations"]["sum"]["buffered"], base["operations"]["sum"]["buffered"])
        self.assertEqual(cases["hubs", "sum_fold"]["operations"]["sum"]["buffered"], 1088)
        self.assertEqual(cases["random", "sum_fold"]["operations"]["sum"]["multi_buffered"], 0)
        self.assertEqual(cases["dense", "sum_fold"]["operations"]["sum"]["buffered"], 512)
        self.assertEqual(cases["dense", "sum_10_fold"]["operations"]["sum"]["buffered"], 32000)

    def test_page_tree_matches_each_resident_fragment_and_descriptor_budget(self):
        builds = list(stream_panel.replay(ROOT / "pages-v10.jsonl"))
        self.assertEqual(sum(r["n"] for r in builds), 56)
        cases = {(r["case"], r["cap"]): r for r in builds}
        for data in ("ontology", "citations", "huge", "wide"):
            for cap in (65536, 4096, 256):
                resident, disk = cases[data, cap], cases[data, f"pages{cap}"]
                self.assertEqual(resident["payload"], disk["payload"])
                self.assertEqual(resident["parts"], disk["parts"])
                self.assertEqual(disk["scratch_bytes"], 0)
                self.assertEqual(disk["image_bytes"] - resident["image_bytes"],
                                 disk["directory_bytes"] + 28 * (disk["windows"] - 1))
        self.assertEqual(cases["huge", "pages256"]["windows"], 3907)
        self.assertEqual(cases["citations", "pages4096"]["directory_bytes"], 5036)
        self.assertEqual(cases["wide", "pages4096"]["image_bytes"], 11261008)

    def test_interval_covers_price_both_positive_and_negative_outcomes(self):
        reports = panel.replay(ROOT / "routes-v9.jsonl")
        self.assertEqual(sum(r["n"] for r in reports), 96)
        cases = {(r["data"], r["arm"]): r for r in reports}
        for graph in ["ontology", "citations", *panel.GENERATED]:
            for arm in panel.ROUTES:
                other = cases[graph, arm]
                ref = cases[graph, "window64" if arm.endswith("64") else "window4"]
                self.assertEqual(ref["payload"], other["payload"])
                self.assertEqual(ref["operations"]["fwd"]["bytes"], other["operations"]["fwd"]["bytes"])
                self.assertEqual(ref["framing"] + 4, other["framing"])
        self.assertEqual(cases["citations", "trained_route4"]["navigation"], 235522)
        self.assertEqual(cases["citations", "route4"]["operations"]["rev"]["bytes"], 3148783)
        self.assertGreater(cases["random", "route4"]["bytes"], 1.9 * cases["random", "window4"]["bytes"])
        self.assertEqual(cases["dense", "route4"]["bytes"], cases["dense", "window4"]["bytes"] + 4)
        self.assertLess(cases["hubs", "trained_route4"]["operations"]["rev"]["bytes"] * 10,
                        cases["hubs", "window4"]["operations"]["rev"]["bytes"])

    def test_streamed_source_and_fragmented_scan_cost(self):
        builds = list(stream_panel.replay(ROOT / "source-v8.jsonl"))
        self.assertEqual(sum(r["n"] for r in builds), 24)
        by_source = {(r["case"], r["cap"]): r for r in builds}
        self.assertTrue(all(r["scratch_bytes"] == 0 for r in builds))
        self.assertEqual(by_source["huge", 4096]["parts"], 245)
        self.assertEqual(by_source["huge", 4096]["sorted"], 0)
        self.assertEqual(by_source["citations", 65536]["image_bytes"], 1101292)
        runs = panel.replay(ROOT / "windows-v8.jsonl")
        self.assertEqual(sum(r["n"] for r in runs), 60)
        by_case = {(r["data"], r["arm"]): r for r in runs}
        for graph in ["ontology", "citations"]:
            for arm, limit in [("window4", 4096), ("window64", 65536)]:
                query = by_case[graph, arm]
                self.assertEqual(query["bytes"], by_source[graph, limit]["image_bytes"])
                self.assertEqual(query["operations"]["pos"]["sorted"], query["rows"])
                self.assertEqual(query["operations"]["pso"]["sorted"], 0)

    def test_selective_forward_support_has_no_hidden_reverse_change(self):
        reports = panel.replay(ROOT / "pruned-v7.jsonl")
        self.assertEqual(sum(r["n"] for r in reports), 96)
        cases = {(r["data"], r["arm"]): r for r in reports}
        for graph in ["ontology", "citations", *panel.GENERATED]:
            for arm in panel.PRUNED:
                ref = cases[graph, "anchor7" if arm.endswith("7") else "anchors"]
                other = cases[graph, arm]
                self.assertEqual(ref["payload"], other["payload"])
                self.assertEqual(ref["operations"]["rev"]["bytes"], other["operations"]["rev"]["bytes"])
                self.assertGreater(other["bytes"], ref["bytes"])
        self.assertEqual(cases["dense", "catalog"]["bytes"], cases["dense", "anchors"]["bytes"] + 4)
        self.assertGreater(cases["citations", "catalog"]["bytes"], cases["citations", "dual"]["bytes"])
        self.assertEqual(cases["citations", "pruned"]["operations"]["fwd"]["bytes"], 1097295)

    def test_reverse_addresses_charge_all_samples_and_positions(self):
        reports = panel.replay(ROOT / "anchors-v6.jsonl")
        self.assertEqual(sum(r["n"] for r in reports), 96)
        cases = {(r["data"], r["arm"]): r for r in reports}
        for graph in ["ontology", "citations", *panel.GENERATED]:
            for before, after in [("band4", "anchor4"), ("band7", "anchor7")]:
                a, b = cases[graph, before], cases[graph, after]
                self.assertEqual(a["payload"], b["payload"])
                self.assertEqual(a["operations"]["fwd"]["bytes"], b["operations"]["fwd"]["bytes"])
                self.assertGreater(b["bytes"], a["bytes"])
        self.assertEqual(cases["citations", "anchors"]["bytes"], 1026112)
        self.assertEqual(cases["citations", "anchors"]["operations"]["rev"]["bytes"], 1757750)
        self.assertGreater(cases["random", "anchors"]["bytes"], cases["random", "dual"]["bytes"])

    def test_segmented_occurrence_counts_and_independent_price(self):
        ledger = ROOT / "bands-v5.jsonl"
        records = json.loads((ROOT / "band-census-v5.json").read_text())
        band_census.verify(records, ledger)
        self.assertEqual(records["citations"]["parts"][0]["bands"]["distinct"], 122822)
        runs = panel.replay(ledger)
        self.assertEqual(sum(r["n"] for r in runs), 84)
        by_case = {(r["data"], r["arm"]): r for r in runs}
        for graph in ["ontology", "citations", *panel.GENERATED]:
            minimum = by_case[graph, "bands"]
            for arm in panel.BANDS:
                self.assertLessEqual(minimum["bytes"], by_case[graph, arm]["bytes"])
                op = by_case[graph, arm]["operations"]
                self.assertEqual(op["adjacent_count"]["decoded"], 0)
                self.assertGreater(op["adjacent_merge"]["decoded"], 0)
        self.assertEqual(by_case["citations", "bands"]["navigation"], 137808)
        traffic = by_case["citations", "band4"]["operations"]
        self.assertEqual(traffic["adjacent_count"]["bytes"], 84629)
        self.assertEqual(traffic["adjacent_merge"]["bytes"], 350191)

    def test_boundary_elimination_preserves_the_minimum_image_price(self):
        original = {(r["data"], r["arm"]): r for r in panel.replay(ROOT / "cover-v4.jsonl")}
        optimized = panel.replay(ROOT / "transfer-v4.jsonl")
        self.assertEqual(sum(r["n"] for r in optimized), 48)
        for row in optimized:
            other = original[row["data"], row["arm"]]
            if row["arm"] != "trained_cover":
                self.assertEqual(row["bytes"], other["bytes"])
            self.assertEqual(row["payload"], other["payload"])

    def test_covered_and_fully_materialized_labels(self):
        results = panel.replay(ROOT / "cover-v4.jsonl")
        self.assertEqual(sum(r["n"] for r in results), 72)
        by_case = {(r["data"], r["arm"]): r for r in results}
        for graph in ["ontology", "citations", *panel.GENERATED]:
            minimal, trained, dual = [by_case[graph, arm] for arm in panel.COVERS]
            self.assertEqual(minimal["payload"], dual["payload"])
            self.assertEqual(minimal["framing"], dual["framing"])
            self.assertLessEqual(minimal["bytes"], trained["bytes"])
            self.assertLessEqual(minimal["bytes"], dual["bytes"])
            self.assertLess(trained["replicas"], dual["replicas"])
        self.assertEqual(by_case["ontology", "cover"]["bytes"], 443181)
        self.assertEqual(by_case["citations", "cover"]["bytes"], 1430170)
        self.assertEqual(by_case["citations", "trained_cover"]["operations"]["rev"]["bytes"], 735384)
        self.assertEqual(by_case["citations", "dual"]["operations"]["rev"]["bytes"], 607244)

    def test_two_partial_projections(self):
        results = panel.replay(ROOT / "margins-v3.jsonl")
        self.assertEqual(sum(r["n"] for r in results), 48)
        by_case = {(r["data"], r["arm"]): r for r in results}
        for graph in ["ontology", "citations", *panel.GENERATED]:
            candidate = by_case[graph, "margins"]
            self.assertLess(candidate["bytes"], by_case[graph, "matched"]["bytes"])
            self.assertEqual(candidate["replicas"], 0)
        self.assertEqual(by_case["ontology", "margins"]["bytes"], 448549)
        self.assertEqual(by_case["citations", "margins"]["bytes"], 1429041)
        self.assertEqual(by_case["citations", "margins"]["navigation"], 4224)
        for axis in ["fwd", "rev"]:
            def charge(arm):
                return by_case["citations", arm]["operations"][axis]["bytes"]
            self.assertGreater(charge("margins"), charge("matched"))

    def test_paired_reverse_traffic_and_unchanged_forward_payload(self):
        results = panel.replay(ROOT / "pairs-v2.jsonl")
        self.assertEqual(sum(r["n"] for r in results), 72)
        by_case = {(r["data"], r["arm"]): r for r in results}
        for graph in ["ontology", "citations", *panel.GENERATED]:
            base = by_case[graph, "sparse"]
            for arm in panel.PAIRS:
                candidate = by_case[graph, arm]
                self.assertEqual(candidate["payload"], base["payload"])
                self.assertEqual(candidate["operations"]["fwd"]["bytes"], base["operations"]["fwd"]["bytes"])
        self.assertGreater(by_case["ontology", "matched"]["bytes"], by_case["ontology", "sparse"]["bytes"])
        self.assertEqual(by_case["citations", "matched"]["bytes"], 1478272)
        self.assertEqual(by_case["citations", "matched"]["operations"]["rev"]["bytes"], 1439734)
        self.assertEqual(by_case["citations", "complete"]["operations"]["rev"]["bytes"], 967791)
        self.assertGreater(by_case["random", "complete"]["operations"]["rev"]["bytes"],
                           by_case["random", "matched"]["operations"]["rev"]["bytes"])

    def test_baseline_profiles(self):
        data = {}
        for file, starts in [("training-v1", 32), ("generated-v1", 56)]:
            reports = panel.replay(ROOT / f"{file}.jsonl")
            self.assertEqual(sum(r["n"] for r in reports), starts)
            for r in reports:
                data[r["data"], r["arm"]] = r
                self.assertEqual(r["n"], 2)
                self.assertEqual(r["operations"]["fwd"]["n"], 192)
        for ds in ["ontology", "citations", "random"]:
            self.assertEqual(data[ds, "auto"]["bytes"], data[ds, "sparse"]["bytes"])
        for ds in ["dense", "hubs", "repeated"]:
            self.assertEqual(data[ds, "auto"]["bytes"], data[ds, "tiled"]["bytes"])
        self.assertEqual(data["citations", "tiled"]["bytes"], 1314544)
        self.assertEqual(data["ontology", "sparse"]["bytes"], 454363)
        self.assertGreater(data["random", "tiled"]["bytes"], data["random", "auto"]["bytes"])
        self.assertEqual(data["random", "copy"]["replicas"], 0)
        self.assertGreater(data["dense", "copy"]["replicas"], 0)

    def test_digest_and_byte_accounting_reject_mutation(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "edited"
            for position, field in [(0, "replicas"), (2, "hash")]:
                lines = (ROOT / "training-v1.jsonl").read_text().splitlines()
                row = json.loads(lines[2])
                row["events"][position][field] += 1
                lines[2] = json.dumps(row)
                path.write_text("\n".join(lines))
                with self.assertRaises(ValueError):
                    panel.replay(path)


if __name__ == "__main__":
    unittest.main()
