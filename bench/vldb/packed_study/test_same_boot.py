"""Exercise all raw records in CI and check the alternative time statistics."""
from pathlib import Path
import unittest

import arm_order
import same_boot


class SameBoot(unittest.TestCase):
    def test_native_and_http_logs_replay_against_the_regenerated_graph(self):
        root = Path(__file__).resolve().parents[2] / "results/vldb-packed-same-boot"
        checked = same_boot.check(root)
        self.assertEqual(checked["integrated"], dict(
            completed=dict(ids=1904, http=1904), zero_resident_workers=476,
            records=dict(build=10, query=3808, trace=80), alternative_reversals=4,
            outcomes=dict(both_faster=399, both_slower=157, reversal=156)))
        self.assertEqual(checked["progressive"], dict(
            completed=dict(ids=6256, http=6256), zero_resident_workers=320,
            records=dict(build=2, query=12512, trace=515), alternative_reversals=45,
            outcomes=dict(both_faster=3904, both_slower=3209, reversal=1539)))

    def test_turn_median_and_ratio_of_medians_can_disagree(self):
        common = ("http", "pair", "warm")
        key = *common, "main", "on"
        cells = {(*common, "q", arm, turn): (worker, ns)
                 for arm, turn, worker, ns in (("main", 0, 0, 100), ("on", 0, 1, 60),
                                               ("on", 1, 2, 3), ("main", 1, 3, 1))}
        pair = arm_order.both_orders(cells, key, "q", 63/101, False)
        self.assertEqual(pair["outcome"], "reversal")
        self.assertTrue(pair["median_order_reversal"])
        self.assertEqual(pair["paired"], 1.8)
        self.assertEqual(pair["earlier"], 3)
        self.assertEqual(pair["later"], 0.6)
        with self.assertRaisesRegex(ValueError, "inconsistent"):
            arm_order.both_orders(cells, key, "q", 63/101, True)
        cells[(*common, "q", "on", 1)] = (4, 3)
        with self.assertRaisesRegex(ValueError, "order was not reversed"):
            arm_order.both_orders(cells, key, "q", 63/101, False)

    def test_stable_lead_includes_preparation_and_strict_ties(self):
        def worker(ordinal, arm, costs):
            for cycle, ticks in enumerate(costs, -1):
                yield dict(ordinal=ordinal, turn=ordinal//2, group="g", mode="ids", arm=arm,
                           status="ok", kind="query", cycle=cycle, wall_ns=3*ticks, ids_ns=ticks)

        rows = [*worker(0, "left", [1, 3, 3]), *worker(1, "right", [3, 1, 1]),
                *worker(2, "right", [1, 1, 1]), *worker(3, "left", [1, 3, 3])]
        key = "ids/g/left/right"
        table = arm_order.cumulative(rows, 2, [("left", "right")])
        self.assertEqual(table[key], dict(earlier=[0.5, 3/7], later=[1.0, 5/7], first_stable_lead=1))
        self.assertIsNone(arm_order.crossover([[0.5, 0.6], [0.4, 1.0]]))
        self.assertEqual(arm_order.crossover([[0.5, 1.1, 0.9], [0.4, 0.6, 0.8]]), 2)
        with self.assertRaisesRegex(ValueError, "missing measured cycle"):
            arm_order.cumulative(rows[:-1], 2, [("left", "right")])

    def test_physical_reads_follow_worker_boundaries(self):
        def sample(repeat, ordinal, reads):
            return dict(kind="query", ordinal=ordinal, mode="ids", panel="g", query="q", arm="a",
                        turn=ordinal, repeat=repeat, resident_bytes=0, ids_ns=2, startup_ns=3,
                        hwm_bytes=4096, read_bytes=reads)

        rows = [sample(0, 0, 8), sample(1, 0, 9), sample(2, 0, 11), sample(0, 1, 4)]
        output = arm_order.profile(rows)
        self.assertEqual(output["ids/g/cold/q/a/0"]["sum_read_bytes"], 8)
        self.assertEqual(output["ids/g/warm/q/a/0"]["sum_read_bytes"], 3)
        self.assertEqual(output["ids/g/cold/q/a/1"]["sum_read_bytes"], 4)
        with self.assertRaisesRegex(ValueError, "inconsistent worker"):
            arm_order.profile([*rows, sample(1, 1, 3)])
