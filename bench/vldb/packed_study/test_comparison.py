"""Validate the schedule and distinguish incomplete, residual and warm calls."""
from collections import defaultdict
import unittest

from check_comparison import check_calls, check_trace, timings
from plan import LIMITS, MODES, PANELS, POLICIES, sessions


class Comparison(unittest.TestCase):
    def test_mirrored_within_each_interface_and_query(self):
        sequence = defaultdict(list)
        for tag in sessions():
            sequence[tag["panel"], tag["mode"], tag["query"]].append(tag["arm"])
        self.assertEqual(set(a for seq in sequence.values() for a in seq), set(POLICIES))
        for panel, (names, arms) in PANELS.items():
            for name in names:
                for mode in MODES:
                    order = sequence[panel, mode, name]
                    self.assertEqual(order, order[::-1])
                    self.assertCountEqual(order[:len(arms)], arms)
        self.assertEqual(len(list(sessions())), 476)

    def test_embedded_and_service_clocks_have_separate_denominators(self):
        rows = [dict(wall_ns=i*10, ids_ns=i, hwm_bytes=10, incremental_read_bytes=100)
                for i in range(1, 101)]
        ids = timings("ids", rows)
        self.assertEqual((ids["p50_ns"], ids["p95_ns"], ids["p99_ns"]), (50, 95, 99))
        self.assertAlmostEqual(ids["clock_qps"] / ids["wall_qps"], 10)
        self.assertEqual(timings("http", rows)["p95_ns"], 950)
        self.assertEqual(ids["sum_read_bytes"], 10000)

    def calls(self):
        for ordinal, tag in enumerate(sessions()):
            for repeat in range(LIMITS["runs"] + 1):
                yield dict(kind="query", ordinal=ordinal, **tag, repeat=repeat, status="ok", start=1,
                           typed=[1, "a"], bytes=1, ids_ns=1, wall_ns=11, startup_ns=2, hwm_bytes=3,
                           read_bytes=repeat+5, resident_bytes=4096 if ordinal == 0 else 0, id_rows=1)

    def test_residual_first_is_never_reported_cold(self):
        answers = defaultdict(lambda: [1, "a"])
        report = check_calls(self.calls(), answers)
        rows = report["timings"]
        self.assertEqual(rows["joint/ids/main/first_residual"]["calls"], 1)
        self.assertEqual(rows["joint/ids/main/cold"]["calls"], 9)
        self.assertEqual(rows["joint/ids/main/warm"]["sum_read_bytes"], 70)
        self.assertNotIn("01-dense", report["paired_time_ratios"]["joint/ids/cold/main/on"])

    def test_order_failures_and_wrong_answers(self):
        for change in (dict(ordinal=1), dict(arm="on"), dict(start=2), dict(status="timeout"),
                       dict(typed=[1, "b"]), dict(id_rows=2), dict(hwm_bytes=0)):
            first = next(self.calls())
            first.update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                check_calls(iter([first]), {"01-dense": [1, "a"]})

    def test_v6_dispatch_cannot_report_direct_v5_frames(self):
        def rows():
            seen = set()
            for tag in sessions():
                arm, query = tag["arm"], tag["query"]
                if POLICIES[arm][1] and (arm, query) not in seen:
                    seen.add((arm, query))
                    yield dict(kind="trace", arm=arm, query=query, events=[
                        "packed_tail action=build shape=dense rows=2 bytes=8 direct_frames=1 osp_frames=0 gap_frames=0"])

        with self.assertRaisesRegex(ValueError, "V6"):
            check_trace(rows())
