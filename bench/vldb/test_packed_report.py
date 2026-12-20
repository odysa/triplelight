import unittest

from packed_report import distribution, summarize


class Report(unittest.TestCase):
    def test_nearest_rank_and_thin_tails(self):
        one = distribution([1])
        self.assertTrue(one["p99_is_max"])
        self.assertEqual(one["serial_qps"], 1000)
        result = distribution(list(range(1, 101)))
        self.assertEqual((result["median_ms"], result["p95_ms"], result["p99_ms"]), (50.5, 95, 99))
        for invalid in (0, -1, float("nan"), float("inf")):
            with self.assertRaises(ValueError):
                distribution([invalid])

    def test_pair_only_successes_and_keep_failures(self):
        def case(mode, arm, turn, ms):
            row = dict(rows_sha256=[0, "digest"], warmup_ms=[9, 7], timed_ms=[ms])
            return dict(mode=mode, arm=arm, turn=turn, success=ms > 0, queries={"q": row})
        report = dict(reference={"answers": {"q": [0, "digest"]}}, cache_scope="fresh process per query",
                      query_sha256={"q": "hash"}, boot=None, os_pages="uncontrolled",
                      attempts=[case("ids", "off", 0, 5), case("ids", "test", 0, 7),
                                case("ids", "off", 1, 0), case("ids", "test", 1, 1),
                                case("http", "test", 0, 20)])
        result = summarize(report, "off")
        _, trial, http = result["summaries"]
        self.assertEqual(trial["paired_latency_ratios"], [7 / 5])
        self.assertEqual(trial["warm"]["n"], 2)
        self.assertEqual(trial["first_process_request"]["median_ms"], 9)
        self.assertFalse(http["paired_turns"])
        self.assertEqual(len(result["failed_attempts"]), 1)
        report["cache_scope"] = "fresh process per suite"
        self.assertIsNone(summarize(report, "off")["summaries"][0]["first_process_request"])
        report["attempts"][1]["queries"]["q"]["rows_sha256"][0] = 2
        with self.assertRaises(ValueError):
            summarize(report, "off")
