import copy
import json
import unittest

import ledger
import recent


class Ledger(unittest.TestCase):
    def test_weighted_dispatch_includes_coupled_and_declined_requests(self):
        data = json.loads((ledger.RESULTS / "vldb-integrated-example/summary.json").read_bytes())
        text = "\n".join(ledger.weighted_sources(data))
        self.assertIn("Tiny | 48 | 32 | 24 | 584 | 140 | 0 of 8", text)
        self.assertIn("Threshold | 60 | 60 | 60 | 1,200 | 240 | 8 of 20", text)
        for name, field in [("tiny", "coupled"), ("threshold", "packed-3-Declined")]:
            changed = copy.deepcopy(data)
            changed[name]["totals"][field] -= 1
            with self.assertRaisesRegex(ValueError, "example dispatch"):
                list(ledger.weighted_sources(changed))

    def test_file_components_include_terms_and_independent_rebuilds(self):
        study = json.loads((ledger.RESULTS / "unified-hybrid/component-check.json").read_bytes())
        text = "\n".join(ledger.role_storage(study))
        self.assertIn("3,686,851 | 12.3021 | +90,523", text)
        self.assertIn("11,682,048 | 11.6612 | -339,432", text)
        self.assertIn("1,087.88–1,089.60 | 487.00–488.34", text)
        for path, why in [
            (("yago", "compact", "packed_terms", "MANIFEST"), "term charges"),
            (("builds", "skew", "max_rss_bytes", "independent"), "grouping coverage"),
            (("yago", "expanded", "native", "pos"), "native total"),
        ]:
            bad = copy.deepcopy(study)
            node = bad
            for key in path[:-1]:
                node = node[key]
            del node[path[-1]]
            with self.assertRaisesRegex(ValueError, why):
                list(ledger.role_storage(bad))
        study["yago"]["compact"]["packed_terms"]["dictionary.unified"]["bytes"] -= 1
        with self.assertRaisesRegex(ValueError, "role component sum"):
            list(ledger.role_storage(study))

    def test_supplied_products_preserve_declines_and_late_controls(self):
        panel = ledger.RESULTS / "role-prefix-panels"
        results = [json.loads((panel / (stem + ".json")).read_bytes())
                   for stem in ("native-v1", "native-v2", "retirement", "held-early")]
        text = "\n".join(ledger.role_execution(*results))
        self.assertIn("Positional | 1,068 | 1,056 | 12", text)
        self.assertIn("Later Early controls | 96 | 96 | 0", text)
        for index, key, edit, why in [
            (1, "steps/role-skew", {"budget_slots": []}, "refusal"),
            (2, "both/role-skew", {"completed": 17}, "denominator"),
        ]:
            bad = copy.deepcopy(results)
            bad[index]["campaigns"][key].update(edit)
            with self.assertRaisesRegex(ValueError, why):
                list(ledger.role_execution(*bad))
        results[3]["campaigns"]["role-compact-label"]["pins"]["packet"]["sha256"] = "f" * 64
        with self.assertRaisesRegex(ValueError, "packet"):
            list(ledger.role_execution(*results))

    def test_sp2_separates_primary_coverage_factorial_savings_and_expression_controls(self):
        folder = ledger.RESULTS / "system-sp2-v1"
        reports = [json.loads((folder / f"{name}.json").read_bytes())
                   for name in ("summary", "factorial", "requests", "comparison")]
        text = "\n".join(ledger.sp2(*reports))
        self.assertIn("1,224 primary requests, 944 verified", text)
        self.assertIn("| AS | 72,631 |", text)
        self.assertIn("rose by 204,892 byte-equivalents", text)
        self.assertIn("| second | 468 | 76 | 68 |", text)
        for index, fields, why in (
            (0, ("panels", "1000000", "modes", "ids", "prime", "main", "statuses",
                 "unexpected_result"), "denominator"),
            (1, ("bytes_saved", "AS", "pos"), "factorial interaction"),
            (2, ("layout", "AS", "calls"), "request charge"),
            (2, ("extra_bytes",), "donor traffic"),
            (3, ("matrix", "system-ids", "agrees"), "comparison"),
        ):
            bad = copy.deepcopy(reports)
            target = bad[index]
            for field in fields[:-1]:
                target = target[field]
            target[fields[-1]] += 1
            with self.assertRaisesRegex(ValueError, why):
                list(ledger.sp2(*bad))

    def test_unified_budgets_include_dictionary_manifest_and_integer_caps(self):
        store = json.loads((ledger.RESULTS / "vldb-wave48/import.json").read_bytes())
        rows = [line for line in ledger.unified(store) if line.startswith("| ")]
        self.assertEqual(rows[1], "| 40% smaller | 15,870,958,856 | 12.661 | 40.00% | 12,784,781,434 | +5,068,452,608 |")
        self.assertEqual(rows[2], "| 12 B/triple | 15,042,813,576 | 12.000 | 43.13% | 11,956,636,154 | +4,240,307,328 |")
        self.assertEqual(rows[3], "| 60% smaller | 10,580,639,237 | 8.440 | 60.00% | 7,494,461,815 | -221,867,011 |")
        self.assertEqual(rows[4], "| 8 B/triple | 10,028,542,384 | 8.000 | 62.09% | 6,942,364,962 | -773,963,864 |")
        for name in store["files_bytes"]:
            bad = copy.deepcopy(store)
            bad["bytes"] -= bad["files_bytes"].pop(name)
            with self.assertRaisesRegex(ValueError, "file charges"):
                list(ledger.unified(bad))
        store["bytes"] += 1
        with self.assertRaisesRegex(ValueError, "file charges"):
            list(ledger.unified(store))

    def test_pareto_includes_a_tradeoff_and_ties_and_excludes_partial_arms(self):
        def build(size, rate):
            return dict(builds=2, store_bytes=size, triples_per_s=rate,
                        peak_rss_bytes=100, peak_temporary_bytes=75)

        builds = dict(reference=build(100, 25), faster=build(100, 26), tie=build(100, 26),
                      smaller=build(98, 20), missing=build(1, 100))
        x = dict(typed={"query": []}, builds=builds)
        for axis in ledger.AXES:
            x[axis] = {arm: dict(attempts=1, outcomes={"ok": 1},
                                 query_ms={"query": 1}, sum_query_medians_ms=1) for arm in builds}
        for error in ("timeout", "memory_limit", "bad_answer"):
            x["ids_cold"]["missing"]["outcomes"] = {error: 1}
            self.assertEqual(ledger.pareto(x), {"faster", "tie", "smaller"})
        x["http_warm"]["faster"]["sum_query_medians_ms"] = 2
        self.assertEqual(ledger.pareto(x), {"tie", "smaller"})

    def test_corpus_coverage_rejects_dropped_failures_or_conflicts(self):
        c = json.loads((ledger.RESULTS / "crj-corpus/summary.json").read_bytes())
        list(ledger.coverage(c))
        d = copy.deepcopy(c)
        d["full"]["full-crj1-http-meeting"]["all"]["statuses"].pop("memory_limit")
        with self.assertRaisesRegex(ValueError, "dispatch denominator"):
            list(ledger.coverage(d))
        c["pairs"]["full-crj1-ids-meeting"]["all"]["counts"]["mismatch"] = 1
        with self.assertRaisesRegex(ValueError, "typed cohort"):
            list(ledger.coverage(c))

    def test_timing_separates_process_starts_from_passes_and_hdt_counts(self):
        c = json.loads((ledger.RESULTS / "crj-corpus/extensions/summary.json").read_bytes())
        list(ledger.subgroup(c))
        d = c["campaigns"]["timing-crj6-crj9-http"]["arms"]["integrated"]
        self.assertGreater(d["starts"], 4)
        d = c["campaigns"]["timing-crj6-crj9-ids"]["arms"]["integrated"]
        self.assertGreater(d["hdt_count_only"], 0)
        d["hdt_matches"] += d["hdt_count_only"]
        with self.assertRaisesRegex(ValueError, "independent comparison"):
            list(ledger.subgroup(c))


class RecentLedger(unittest.TestCase):
    def test_signed_comparison_uses_pairs_and_keeps_ties(self):
        data = {"count_ns": {"a": {"blocks": [1, 10, 200]}, "b": {"blocks": [1, 20, 1]}}}
        self.assertEqual(recent._ratio(data, "a/b", 3), "1.0000 (1/3)")
        data["count_ns"]["b"]["blocks"][0] = 0
        with self.assertRaisesRegex(ValueError, "positive clocks"):
            recent._ratio(data, "a/b", 3)

    def test_paired_rows_cannot_be_replaced_or_dropped(self):
        rows = recent._rows(ledger.RESULTS.parent / "vldb/sp2/ordered/full01/paired.tsv")
        with self.assertRaisesRegex(ValueError, "roster"):
            list(recent._ordered_cells(rows[:-1] + [rows[0]]))
        for row in rows:
            row["shared"] = "0"
        with self.assertRaisesRegex(ValueError, "denominator"):
            list(recent._ordered_cells(rows))

    def test_direction_ranges_preserve_incomplete_passes_and_signed_changes(self):
        path = ledger.RESULTS / "wd-directions-01/contrast.json"
        records = json.loads(path.read_bytes())
        rows = list(recent._direction_rows(records))
        self.assertEqual(rows[0][2], "-10.269 to -4.038")
        self.assertEqual(rows[1][2], "+1.303 to +9.580")
        self.assertEqual(rows[0][-1], "87 to 119")
        records["meeting-ids"]["outcomes"].pop("timeout")
        with self.assertRaisesRegex(ValueError, "coverage"):
            list(recent._direction_rows(records))
        records = json.loads(path.read_bytes())
        records["paired-http"]["contrast"]["rest_ns"] += 1
        with self.assertRaisesRegex(ValueError, "split"):
            list(recent._direction_rows(records))

    def test_saturation_requires_all_four_api_and_start_pairs(self):
        path = ledger.RESULTS / "wd-saturation-01/analysis/tables/summary.tsv"
        summary = recent._rows(path)
        rows = list(recent._saturation_rows(summary))
        self.assertEqual([row[-1] for row in rows], ["1/8", "1/8", "5/8", "5/8"])
        self.assertTrue(all(float(row[1]) < 1 for row in rows))
        self.assertEqual([float(row[2]) > 1 for row in rows], [False, False, True, True])
        first = next(r for r in summary if (r["control"], r["candidate"]) == ("4", "5"))
        for bad in [summary + [first], [r for r in summary if r is not first]]:
            with self.assertRaisesRegex(ValueError, "saturation coverage"):
                list(recent._saturation_rows(bad))

    def test_merge_filter_requires_two_complete_acquisitions(self):
        calls = recent._rows(ledger.RESULTS / "merge-sip-01/calls.tsv")
        results = list(recent._merge_sip_rows(calls))
        self.assertEqual(len(results), 6)
        self.assertEqual(results[0], ["Original", "skew", "1.3917", "1.5330", "1.1113", "1.0060"])
        self.assertEqual(results[3], ["Rerun", "skew", "1.3736", "1.5843", "1.0719", "1.0708"])
        for bad in (calls[1:], calls + calls[:1], [dict(calls[0], n="23"), *calls[1:]]):
            with self.assertRaisesRegex(ValueError, "merge filter coverage"):
                list(recent._merge_sip_rows(bad))

    def test_crj_full_sweeps_keep_primary_coverage_and_sensitivity(self):
        r = json.loads(recent._replay(ledger.RESULTS / "wd-linux-crj-01/replay.py"))
        rows = list(recent._crj_sweeps(r))
        self.assertEqual([x[1] for x in rows], [1236, 1232, 1236, 1232])
        self.assertEqual([x[4] for x in rows], ["1.11786", "1.01332", "1.12961", "1.01457"])
        self.assertEqual(rows[0][-2:], [74, 119])
        self.assertEqual(rows[2][-2:], [42, 38])
        grades = r["replay"]["sessions"]["full-S-http"]["grades"]
        grades.update(match=1237, unverified=15)
        with self.assertRaisesRegex(ValueError, "full sweep grades"):
            list(recent._crj_sweeps(r))
        grades.update(match=1236, unverified=16)
        r["modes"]["ids"]["same_trial"]["panels"]["without_four"]["assigned"] += 1
        with self.assertRaisesRegex(ValueError, "comparison coverage"):
            list(recent._crj_sweeps(r))
