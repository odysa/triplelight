import copy
import json
import unittest

import ledger


class Ledger(unittest.TestCase):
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
