"""Checks specific to the cross-archive comparison and its timing estimates."""

from copy import deepcopy
import gzip
from itertools import product
import unittest

from . import replay, report


class PanelTests(unittest.TestCase):
    def test_arms_are_bound_to_immutable_archives(self):
        pins = replay.checksums(replay.ROOT)
        self.assertEqual(len(pins), 12)
        name = replay.archive_name("Pi-forward")
        raw = (replay.ROOT / name).read_bytes()
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            replay.audit.check(raw, pins[replay.archive_name("Ph-forward")])
        pack = replay.audit.parse(gzip.decompress(raw))
        start = pack["series"][0]["before"]["start_ns"]
        replay.binding(pack, "ids", "forward", 0)
        with self.assertRaisesRegex(ValueError, "overlapping"):
            replay.binding(pack, "ids", "forward", start)
        for mode, policy in (("http", "forward"), ("ids", "reverse")):
            with self.assertRaisesRegex(ValueError, "treatment"):
                replay.binding(pack, mode, policy, 0)
        pack["receipt"]["physical"] = {"sip": "off"}
        with self.assertRaisesRegex(ValueError, "treatment"):
            replay.binding(pack, "ids", "forward", 0)

    def test_partial_series_cannot_join_the_warm_comparison(self):
        case = dict(case="a", startup_verified=True, observed_cold=True)
        calls = [dict(window=w, reference="match") for w in ["initial"] + ["warm"] * 3]
        series = dict(case, attempts=calls)
        self.assertEqual(replay.cohort([series], ["a"], "ids"), [calls])
        for change in (dict(reference="mismatch"), dict(window="repeat_after_failure")):
            altered = deepcopy(series)
            altered["attempts"][2].update(change)
            with self.assertRaisesRegex(ValueError, "unmatched"):
                replay.cohort([altered], ["a"], "ids")
        with self.assertRaisesRegex(ValueError, "launch"):
            replay.cohort([dict(series, observed_cold=False)], ["a"], "ids")

    def test_refused_calls_stay_in_the_cost_denominator(self):
        calls = [dict(status="ok", reference="match", window=w, wall_ns=20, mode_ns=5)
                 for w in ["initial"] + ["warm"] * 3]
        refusal = dict(status="oversized_bytes", reference="incomplete", window="initial", wall_ns=120)
        blocked = dict(status="blocked", window="blocked")
        case = dict(startup_verified=True, observed_cold=True, startup_ns=15, peak_bytes=42)
        cases = [
            dict(case, case="a", attempts=calls, worker_outcome="complete"),
            dict(case, case="b", attempts=[refusal] + [blocked] * 3, worker_outcome="oversized_bytes"),
        ]
        summary = dict(receipt_sha256="", modes={"http": replay.audit.summarize(cases)})
        pack = dict(samples=[dict(sample=c) for c in calls + [dict(refusal, aborted=True)]] + [{}] * 3,
                    series=[dict(stopped_ns=200, begin_ns=10)] * 2,
                    workers=[dict(final=dict(max_events=0, oom=0, oom_kill=0))] * 2)
        row = replay.aggregate(pack, summary, "", "http", ["a"], {})
        self.assertEqual(row["counts"]["blocked"], 3)
        self.assertEqual(row["counts"]["attempted"], 5)
        self.assertEqual(row["counts"]["verified"], 4)
        self.assertEqual(row["counts"]["aborted"], 1)
        self.assertEqual(row["all_requests_wall_ns"], 200)
        self.assertEqual(row["warm_wall_ns"], [60, 20, 20, 20])
        self.assertEqual(row["cap_wall_ns"], 120)
        self.assertEqual(row["peak_bytes"], 42)
        with self.assertRaisesRegex(ValueError, "row-cap"):
            replay.cohort(cases, ["a"], "ids")

    def test_refusal_count_is_checked_separately(self):
        calls = [dict(window=w, status="oversized_rows", reference="incomplete")
                 for w in ["initial"] + ["repeat_after_failure"] * 3]
        case = dict(case="b", startup_verified=True, observed_cold=True, worker_outcome="complete", attempts=calls)
        summary = dict(modes={"ids": replay.audit.summarize([case])})
        pack = dict(samples=[dict(sample=dict(call, case="b", id_rows=100_001)) for call in calls])
        with self.assertRaisesRegex(ValueError, "count"):
            replay.aggregate(pack, summary, "", "ids", [], {"b": [100_002, ""]})

    def test_resampling_keeps_multiplicity_and_negative_differences(self):
        for values in ((-7, 0, 1, 1), (1, 1, 1), (12, -50, 5, 10, 6)):
            ordered = sorted(map(sum, product(values, repeat=len(values))))
            expected = [ordered[(p * len(ordered) - 1) // 40] for p in (1, 39)]
            self.assertEqual(report.resample_bounds(values), expected)

    def test_case_and_repeat_weights(self):
        ref = dict(warm_case_wall_ns=[30_000_000] * 9, warm_round_wall_ns=[90_000_000] * 3)
        arm = deepcopy(ref)
        arm["warm_case_wall_ns"][0] += 27_000_000
        with self.assertRaisesRegex(ValueError, "margins"):
            report.paired(arm, ref)
        arm["warm_round_wall_ns"][2] += 27_000_000
        delta = report.paired(arm, ref)
        self.assertEqual(delta["mean"], 1)
        self.assertEqual(delta["by_case"], [9] + [0] * 8)
        self.assertEqual(delta["by_round"], [0, 0, 3])
        self.assertEqual(delta["leave_one_out"], [0] + [1.125] * 8)
        self.assertEqual((delta["shorter"], delta["ties"]), (0, 8))
        self.assertEqual(report.paired(ref, arm)["shorter"], 1)
