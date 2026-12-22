"""Same-boot sequencing and failure-inclusive denominators."""

import unittest
from copy import deepcopy

from . import fresh_pair as replay


def fixture():
    return {
        tag: dict(
            tag=tag,
            boot_sha256=replay.BOOT,
            kernel="7.0.0-1021-gcp",
            build=deepcopy(replay.BUILD),
            utc_seconds=dict(started=t * 4, complete=t * 4 + 3),
            evidence={"inputs_sha256": {"samples.jsonl": str(t)}},
        )
        for t, tag in enumerate(replay.SEQUENCE, 1)
    }


class Order(unittest.TestCase):
    def test_gates_and_sweeps(self):
        replay.schedule(fixture())
        for tag in replay.SEQUENCE:
            runs = fixture()
            del runs[tag]
            with self.subTest(missing=tag), self.assertRaises(ValueError):
                replay.schedule(runs)

    def test_same_boot_build_and_inputs(self):
        for path in (
            ("boot_sha256",),
            ("kernel",),
            ("build", "source"),
            ("build", "package_sha256"),
            ("build", "workers", "http"),
            ("build", "workers", "ids"),
        ):
            runs = fixture()
            row = runs[replay.SWEEPS[-1]]
            for k in path[:-1]:
                row = row[k]
            row[path[-1]] = "0" * len(row[path[-1]])
            with self.subTest(path=path), self.assertRaises(ValueError):
                replay.schedule(runs)
        runs = fixture()
        first, second = (runs[tag] for tag in replay.SWEEPS[:2])
        second["evidence"] = first["evidence"]
        with self.assertRaises(ValueError):
            replay.schedule(runs)

    def test_overlap_and_crossover(self):
        runs = fixture()
        a, b = (runs[tag]["utc_seconds"] for tag in replay.SWEEPS[-2:])
        b["started"] = a["complete"] - 1
        with self.assertRaises(ValueError):
            replay.schedule(runs)
        a["started"], b["started"] = b["started"], a["started"]
        with self.assertRaises(ValueError):
            replay.schedule(runs)

    def test_answer_selection_and_denominator(self):
        def trial(values):
            outcomes = {k: o for k, (o, _, _) in enumerate(values)}
            return dict(
                evidence={"modes": {"ids": {"outcomes": outcomes}}},
                clocks={"ids": {k: [w, t] for k, (_, w, t) in enumerate(values)}},
            )

        a, b = [3, "x"], [3, "y"]
        base = trial(
            [(a, 100, 90), (a, 7, 5), (a, 44, 40), ("memory_limit", 1000, None)]
        )
        new = trial([(a, 200, 190), (a, 6, 3), (b, 21, 10), (a, 10, 9)])
        r = replay.partition(base, new, "ids", range(4))
        self.assertEqual(r["matched"]["net_ns"], 98)
        self.assertEqual(r["matched"]["slower"]["n"], 1)
        self.assertEqual(r["assigned"]["net_ns"], -914)
        self.assertEqual(r["assigned"]["faster"]["n"], 3)


class Receipts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result = replay.report(replay.ROOT)

    def test_disagreements_and_incomplete_cases(self):
        r = self.result
        self.assertEqual(r["disagreements"], dict(typed={}, known_rows={}))
        self.assertEqual(len(r["gates"]), 2)
        for gate in r["gates"].values():
            self.assertEqual(set(gate), {"ids", "http"})
            for arm in gate.values():
                self.assertEqual(arm["selected"], 30)
                self.assertEqual(arm["counts"]["match"], 13)
                self.assertEqual(arm["counts"]["neither"], 17)
                self.assertEqual(arm["counts"]["mismatch"], 0)
        for run in r["validation"].values():
            self.assertEqual(run["attempts"], 2658)
            self.assertEqual(run["matched"], run["typed"])
            self.assertEqual(run["mismatches"], {})
            self.assertEqual(run["no_reference"], {})
            self.assertEqual(run["incomplete"]["unsupported_bnode"], 44)
            self.assertEqual(
                sum(run["incomplete"].values()) + run["matched"]["queries"], 2658
            )

    def test_paired_queries_and_missing_results(self):
        for mode, same, faster, slower, more in (
            ("ids", 1209, 829, 380, 5),
            ("http", 1211, 728, 483, 4),
        ):
            pairs = self.result["paired"][mode]
            joint = pairs["matched"]["all"]
            self.assertEqual(joint["counts"]["match"], same)
            self.assertEqual(joint["lost"], [])
            self.assertEqual(len(joint["gained"]), more)
            self.assertFalse(
                set(joint["gained"]) & set(self.result["historical"]["active"])
            )
            self.assertEqual((joint["faster"], joint["slower"]), (faster, slower))
            clocks = pairs["clock_changes"]["all"]
            self.assertEqual(clocks["matched"]["slower"]["n"], slower)
            self.assertEqual(
                sum(clocks["assigned"][key]["n"] for key in ("faster", "slower"))
                + clocks["assigned"]["tied"],
                2658,
            )
            self.assertEqual(pairs["matched"]["active"]["faster"], 9)

    def test_clock_totals_can_disagree_with_quantiles(self):
        http = self.result["paired"]["http"]["matched"]["all"]
        earlier, later = http["left_typed_clock"], http["right_typed_clock"]
        self.assertGreater(later["sum_ns"], earlier["sum_ns"])
        for key in ("p50_ns", "p95_ns", "p99_ns"):
            self.assertLess(later[key], earlier[key])
