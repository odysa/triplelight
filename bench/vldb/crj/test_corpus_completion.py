"""Independent small-state checks of fixed-denominator completion accounting."""
from itertools import product
from types import SimpleNamespace
import unittest

import corpus
import corpus_completion as profile
import corpus_order as order
from corpus_pack import RESULTS


class Completion(unittest.TestCase):
    def test_all_bounded_integer_restart_allocations(self):
        for walls in product(range(1, 4), repeat=3):
            for flags in product((False, True), repeat=3):
                followers = {i for i, f in enumerate(flags) if f}
                values = dict(enumerate(walls))
                for t in (1, 2, 3, 4):
                    measured = profile.bounds(values, followers, 3, t)
                    direct = []
                    for extra in product(*(range(4) if f else (0,) for f in flags)):
                        if sum(extra) <= 3:
                            actual = [w + d for w, d in zip(walls, extra)]
                            direct.append((sum(w <= t for w in actual), sum(max(0, t - w) for w in actual)))
                    for i, name in enumerate(("typed_by_deadline", "integrated_typed_ns")):
                        outcomes = [row[i] for row in direct]
                        self.assertEqual(measured[name], [min(outcomes), max(outcomes)])

    def test_transition_and_restricted_mean_with_a_failed_fast_exchange(self):
        def sweep(statuses, ns, seconds):
            values = {k: (v, v if statuses[k] == "ok" else None) for k, v in enumerate(ns)}
            return SimpleNamespace(keys=list(values), states=dict(enumerate(statuses)), mode="http",
                                   clocks=values, seconds=seconds, following={2},
                                   residual=seconds * order.SECOND - sum(ns))

        left = sweep(["ok", "ok", "timeout"], [10, 11, profile.HORIZON], 61)
        right = sweep(["ok", "oversized_bytes", "memory_limit"], [7, 1, 1], 3)
        out = profile.reconcile(left, right, [0])
        self.assertEqual(out["job_delta_ns"], -58 * order.SECOND)
        self.assertEqual(out["all"]["restricted_wait_delta_ns"], profile.HORIZON - 14)
        self.assertEqual(out["all"]["gap"]["positive_area_ns"], 3)
        self.assertEqual(out["all"]["gap"]["negative_area_ns"], 11 - profile.HORIZON)
        self.assertEqual(out["all"]["deadlines_ms"]["1"]["left"], 1)
        self.assertEqual(out["all"]["transitions"]["ok->oversized_bytes"]["wall_faster"], 1)
        self.assertEqual(out["all"]["transitions"]["timeout->memory_limit"]["restricted_wait_delta_ns"], 0)

    def test_zero_and_horizon_boundaries(self):
        t = profile.HORIZON
        left, right = {"a": t + 1}, {"a": t}
        gap = profile.distribution(left, right, 1)
        self.assertEqual(gap["max_gap_and_first_ns"], (1, t))
        self.assertEqual(gap["positive_area_ns"], 0)
        self.assertEqual(profile.bounds({}, set(), 0, t)["typed_by_deadline"], [0, 0])
        self.assertEqual(profile.bounds(right, {"a"}, 1, t)["typed_by_deadline"], [0, 1])
        self.assertEqual(profile.bounds(right, {"a"}, 0, t)["typed_by_deadline"], [1, 1])

    def test_replay_control_report(self):
        folder = RESULTS / "crj-corpus"
        data = profile.report(*corpus.load(folder))
        self.assertEqual(corpus.encoded(data), (folder / "order/deadline-controls.json").read_bytes())

    def test_all_published_policies_against_independent_deltas(self):
        folder = RESULTS / "crj-corpus"
        runs, manifest = corpus.load(folder)
        for policy in order.POLICIES:
            path = folder / "order" / ("deadline-" + policy + ".json")
            if not path.exists():
                continue
            expected = profile.report(runs, manifest, policy)
            self.assertEqual(corpus.encoded(expected), path.read_bytes())
            for mode, outcome in expected["comparisons"].items():
                raw = profile.tsv(runs, expected, mode)
                self.assertEqual(profile.digest(raw), expected["ledger_tsv_sha256"][mode])
                table = raw.decode().splitlines()
                self.assertEqual(len(table), 2659)
                header = table[0].split("\t")
                rows = [dict(zip(header, row.split("\t"), strict=True)) for row in table[1:]]
                for name, chosen in (("all", rows), ("active", [r for r in rows if r["active"] == "1"]),
                                     ("outside", [r for r in rows if r["active"] == "0"])):
                    area = outcome[name]["restricted_wait_delta_ns"]
                    self.assertEqual(area, sum(int(r["restricted_wait_delta_ns"]) for r in chosen))
                    for ms, sample in outcome[name]["deadlines_ms"].items():
                        for arm in ("control", "candidate"):
                            n = sum(r[arm + "_status"] == "ok" and int(r[arm + "_wall_ns"]) <= int(ms) * 10**6
                                    for r in chosen)
                            self.assertEqual(n, sample[arm]["typed_by_deadline"][1])

    def test_real_control_self_comparison(self):
        runs, _ = corpus.load(RESULTS / "crj-corpus")
        control = order.Sweep(runs[corpus.BASE.format("http")])
        active = [k for k, rows in runs[corpus.OBSERVER]["observations"].items() if any(b["eligible"] for b in rows)]
        out = profile.reconcile(control, control, active)
        self.assertEqual(out["all"]["attempts"], 2658)
        self.assertEqual(out["all"]["control_typed"], 1211)
        self.assertEqual(out["all"]["restricted_wait_delta_ns"], 0)
        self.assertEqual(out["residual_delta_ns"], 0)
        self.assertEqual(out["active"]["deadlines_ms"]["60000"]["control"]["typed_by_deadline"], [9, 9])
        self.assertEqual(out["all"]["deadlines_ms"]["60000"]["control"]["typed_by_deadline"], [1163, 1211])
        # Substitute the same immutable receipt in both columns, in memory only.
        runs["full-crj1-http-meeting"] = runs[corpus.BASE.format("http")]
        result = dict(policy="meeting", comparisons={"http": out}, active=active)
        rows = profile.tsv(runs, result, "http").decode().splitlines()
        self.assertEqual(len(rows), 2659)
        columns = rows[0].split("\t")
        slots = [dict(zip(columns, row.split("\t"), strict=True)) for row in rows[1:]]
        self.assertEqual(sum(x["matched_typed_delta_ns"] == "0" for x in slots), 1211)
        self.assertEqual(sum(x["matched_typed_delta_ns"] == "" for x in slots), 1447)
        self.assertEqual(sum(x["control_after_restart"] == "1" for x in slots), 531)
        self.assertEqual([x["id"] for x in slots if x["active"] == "1"], active)
        self.assertTrue(all(x["restricted_wait_delta_ns"] == "0" for x in slots))



if __name__ == "__main__":
    unittest.main()
