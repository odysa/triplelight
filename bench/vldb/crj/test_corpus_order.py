"""Independent enumeration of restart allocations and replay of every baseline exchange."""
from itertools import product
from types import SimpleNamespace
import unittest

import corpus
import corpus_order as order
from corpus_pack import RESULTS, encoded


class Allocations(unittest.TestCase):
    def test_every_small_nonnegative_allocation(self):
        for n in range(1, 5):
            for costs in product((1, 2, 4), repeat=n):
                for mutable in product((False, True), repeat=n):
                    budget = 3
                    choices = [range(budget + 1) if x else (0,) for x in mutable]
                    outcomes = [sorted(x + y for x, y in zip(costs, allocation))
                                for allocation in product(*choices) if sum(allocation) <= budget]
                    measured = order.quantile_bounds(costs, mutable, budget)
                    for p in order.PERCENTILES:
                        rank = (p * n + 99) // 100
                        possible = [out[rank - 1] for out in outcomes]
                        self.assertEqual(measured[f"p{p}_ns"], [min(possible), max(possible)])

    def test_no_exposure_or_budget(self):
        self.assertEqual(order.quantile_bounds([], [], 1)["p95_ns"], None)
        one = order.quantile_bounds([64], [False], 10**15)
        self.assertEqual(one["p99_ns"], [64, 64])
        self.assertEqual(order.quantile_bounds([64], [True], 0), one)
        self.assertEqual(order.quantile_bounds([2, 2, 2], [True] * 3, 4)["p50_ns"], [2, 4])
        with self.assertRaises(ValueError):
            order.quantile_bounds([4], [], 1)

    def test_terminal_abort_does_not_force_another_start(self):
        self.assertEqual(order.followers("abcd", {"a", "b", "d"}), {"b", "c"})
        self.assertEqual(order.followers("dcba", {"a", "b", "d"}), {"c", "a"})

    def test_paired_typed_intersection_and_order(self):
        def run(tag, mode, scale, last):
            return SimpleNamespace(tag=tag, mode=mode, keys=["a", "b", "c"], typed=["a", "b", "c"],
                                   outcomes=dict(a=[2, "h"], b=[3, "i"], c=[5, last]), following=set(),
                                   clocks=dict(a=[scale, scale], b=[scale, scale], c=[100, 100]))

        base = dict(ids=run("BI", "ids", 16, "j"), http=run("BH", "http", 8, "j"))
        new = dict(ids=run("NI", "ids", 4, "j"), http=run("NH", "http", 8, "k"))
        crossed = order.crossover(base, new, ["b"], ["BI", "BH", "NH", "NI"])
        self.assertEqual(crossed["common"]["n"], 2)
        self.assertEqual(crossed["common"]["opposite_order_geomean"], 2)
        self.assertEqual(crossed["active"]["n"], crossed["outside"]["n"])
        same = order.crossover(base, new, ["b"], ["BI", "BH", "NI", "NH"])
        self.assertIsNone(same["common"]["opposite_order_geomean"])
        new["http"].following.add("b")
        stats = order.paired(base["http"], new["http"], ["a"])
        self.assertEqual(stats["typed"]["n"], 2)
        self.assertEqual(stats["by_restart"]["other/after"]["n"], 1)
        self.assertEqual(stats["restart_exposure_changed"], ["b"])


class PublishedSweeps(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = RESULTS / "crj-corpus"
        cls.runs, cls.digests = corpus.load(cls.folder)
        cls.report = order.report(cls.runs, cls.digests)
        cls.http = cls.report["sweeps"][corpus.BASE.format("http")]

    def test_control_document(self):
        self.assertEqual(encoded(self.report), (self.folder / "order/controls.json").read_bytes())
        self.assertEqual(self.http["workers"]["starts"], 532)
        self.assertEqual(self.http["workers"]["singletons"], 97)
        self.assertEqual(self.http["after_restart"]["typed_clock"]["n"], 248)
        self.assertEqual(self.http["after_restart"]["statuses"]["oversized_bytes"], 97)
        self.assertEqual(self.http["reversed_fixed_service"]["active_observed"], [])
        self.assertEqual(self.http["reversed_fixed_service"]["active_reversed"], ["c2rpqs/234", "c2rpqs/123"])
        self.assertEqual(self.http["reversed_fixed_service"]["changed"], 854)

    def test_all_attempts_and_complete_worker_lifetimes(self):
        for tag, run in self.runs.items():
            if not tag.startswith("full-"):
                continue
            sweep = order.Sweep(run)
            rows = list(sweep.ledger())
            self.assertEqual(len(rows), 2658)
            ends = {row[5]: row[0] for row in rows}
            self.assertEqual(list(ends.values()), [s["last"] for s in sweep.segments])
            self.assertEqual(sum(row[9] for row in rows) + 1, len(sweep.segments))
            for row in rows:
                self.assertEqual(row[3] is not None, row[1] == "ok")
                self.assertLessEqual(row[7], row[8])
                if row[1] == "oversized_rows":
                    if sweep.mode == "ids":
                        self.assertGreater(row[4], 100000)
                    else:
                        self.assertIsNone(row[4])

    def test_observed_and_reverse_wait_identities(self):
        for r in self.report["sweeps"].values():
            forward = r["serial"]
            reverse = r["reversed_fixed_service"]["serial"]
            walls = r["all"]["wall"]["sum_ns"]
            typed = forward["by_status"]["ok"]["wall_ns"]
            self.assertEqual(forward["wait_ns"] + reverse["wait_ns"], (r["attempts"] - 1) * walls)
            self.assertEqual(forward["typed_wait_ns"] + reverse["typed_wait_ns"], r["typed"] * walls - typed)
            self.assertEqual(sum(v["wall_ns"] for v in forward["by_status"].values()), walls)

    def test_policy_replay_when_available(self):
        for policy in order.POLICIES:
            path = self.folder / "order" / (policy + ".json")
            if path.exists():
                expected = order.report(self.runs, self.digests, policy)
                self.assertEqual(encoded(expected), path.read_bytes())
                self.assertTrue(expected["comparisons"])
                self.assertEqual("order_sensitivity" in expected, not expected["pending"])


if __name__ == "__main__":
    unittest.main()
