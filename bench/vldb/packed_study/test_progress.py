"""The coverage trial must expose real saved validations and every timed request."""
from collections import defaultdict
import unittest

from check_progress import check_measurements, check_traces
from plan import LIMITS, MODES
from progress_plan import POLICIES, PROLOGUE, WORKLOADS, calls, diagnostics, schedule


class Progress(unittest.TestCase):
    def test_mirror_only_reorders_the_arms(self):
        sequence = defaultdict(list)
        for tag in schedule():
            sequence[tag["mode"], tag["group"]].append(tag["arm"])
        for mode in MODES:
            for group in WORKLOADS:
                arms = sequence[mode, group]
                self.assertEqual(arms, arms[::-1])
                self.assertCountEqual(arms[:len(POLICIES)], POLICIES.keys())
        self.assertEqual(len(list(schedule())), 320)
        self.assertEqual(len(list(self.measurements())), 12512)
        self.assertEqual(len(list(self.traces())), 515)
        primed = list(calls("primed", 1))
        self.assertEqual(primed, [(-1, name) for name in PROLOGUE] + list(calls("ascending", 1)))

    def measurements(self):
        for ordinal, tag in enumerate(schedule()):
            for i, (cycle, query) in enumerate(calls(tag["group"], LIMITS["runs"])):
                yield dict(kind="query", ordinal=ordinal, **tag, request=i, cycle=cycle, query=query,
                           typed=[1, "ok"], status="ok", bytes=8, start=1, id_rows=1, startup_ns=2,
                           ids_ns=10, wall_ns=20, hwm_bytes=40, read_bytes=i, resident_bytes=0)

    def test_priming_and_first_request_are_not_warm_repeats(self):
        stats = check_measurements(self.measurements(), defaultdict(lambda: [1, "ok"]), True)
        self.assertEqual(stats["first_requests"], {"cold": 320})
        for phase, calls_per_worker in (("cold", 1), ("prologue", 7), ("first_cycle", 11), ("repeat", 77)):
            self.assertEqual(stats["timings"]["ids/primed/main/" + phase]["calls"], 2*calls_per_worker)

    def test_changed_input_or_skipped_observations_are_errors(self):
        for change in (dict(ordinal=1), dict(cycle=1), dict(arm="off"), dict(request=1),
                       dict(query="01-dense"), dict(status="timeout"), dict(typed=[2, "ok"]),
                       dict(resident_bytes=None), dict(id_rows=0), dict(start=2)):
            with self.subTest(change=change), self.assertRaises((ValueError, TypeError)):
                row = next(self.measurements())
                row.update(change)
                check_measurements(iter([row]), defaultdict(lambda: [1, "ok"]), True)

    def traces(self, saved=2, skip=False):
        for group, arm in diagnostics():
            for cycle, query in calls(group, 1):
                progressive = arm in ("progressive", "gallop")
                mode = "progressive" if progressive else "fence"
                visits = 1 if progressive else 3
                events = [f"packed_filter mode={mode} input_rows=64 target_blocks=4 visits={visits} direct_frames=0"]
                if progressive and not skip:
                    events.append(f"packed_progressive targets=1 reused={saved}")
                yield dict(kind="trace", group=group, arm=arm, cycle=cycle, query=query,
                           typed=[1, "ok"], status="ok", events=events)

    def test_coverage_savings_are_checked_against_the_control(self):
        answers = defaultdict(lambda: [1, "ok"])
        trace = check_traces(self.traces(), answers)
        self.assertEqual(len(trace["aligned"]), 103)
        self.assertFalse(trace["changed_dispatch"])
        with self.assertRaisesRegex(ValueError, "saved reads"):
            check_traces(self.traces(saved=3), answers)
        with self.assertRaisesRegex(ValueError, "missing coverage"):
            check_traces(self.traces(skip=True), answers)
