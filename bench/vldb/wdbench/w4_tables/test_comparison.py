"""Synthetic controls for the offline W1 to W4 join. No published timings needed."""
from copy import deepcopy
from itertools import product
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import comparison as c


def answer(t, key="x", reference="match"):
    return dict(status="ok", reference=reference, typed=[1, key], ids_ns=t, http_ns=t, wall_ns=t+1)


def fixture():
    keys = ["paths/1", "c2rpqs/2", "opts/3", "opts/4", "single_bgps/5", "multiple_bgps/6"]
    masks = ["1111", "1111", "0111", "0101", "0001", "1111"]
    clocks = [(40, 10, 30, 40), (3, 6, 5, 12)]
    runs = {}
    for m in c.MODES:
        for i, arm in enumerate(c.ARMS):
            rows = runs[arm+"-"+m] = {}
            for j, k in enumerate(keys):
                if j == 5:
                    rows[k] = answer(10, k, "unverified")
                elif masks[j][i] == "0":
                    rows[k] = dict(status="memory_limit")
                else:
                    rows[k] = answer(clocks[j][i] if j < 2 else 9, k)
    runs["W4/X-http"][keys[1]] = dict(status="timeout")
    return keys, keys[:5], runs, [], dict(same_boot=True, same_kernel=True)


class Comparison(unittest.TestCase):
    def test_all_binary_patterns_are_preserved(self):
        cases = {str(i): pattern for i, pattern in enumerate(product((c.MATCH, "timeout"), repeat=4))}
        result = c.memberships(cases, {c.MATCH})
        self.assertEqual(len(result["patterns"]), 16)
        for edge in result["edges"].values():
            self.assertEqual((edge["both"]["n"], len(edge["gained"]), len(edge["lost"]), edge["neither"]),
                             (4, 4, 4, 4))
        self.assertEqual(len(result["W4_losses_with_both_P_present"]), 2)
        self.assertEqual(len(result["W4_losses_after_repeat_P_gain"]), 2)

    def test_distinct_intersections_and_control_ambiguity(self):
        doc, rows = c.analyze(*fixture())
        self.assertFalse(doc["review"])
        self.assertEqual(doc["shared_eight"]["n"], 1)
        self.assertEqual(doc["assignments"], 48)
        self.assertEqual(len(rows.splitlines()), 7)
        ids = doc["modes"]["ids"]
        self.assertEqual(ids["typed"]["four"]["n"], 3)
        self.assertEqual(ids["verified"]["four"]["n"], 2)
        self.assertEqual(ids["verified"]["W4_gains_after_repeat_P_loss"], ["opts/4"])
        self.assertEqual(ids["verified"]["W4_gains_with_both_P_absent"], ["single_bgps/5"])
        self.assertEqual(ids["verified"]["W1_gains_retained_through_X"], ["opts/3"])
        self.assertEqual(doc["modes"]["http"]["verified"]["edges"]["W4"]["lost"], ["c2rpqs/2"])
        self.assertIn(b"Repeated P", c.review(doc))

    def test_signed_deltas_use_query_pairs_and_same_clock(self):
        doc, _ = c.analyze(*fixture())
        t = doc["modes"]["ids"]["timing"]
        common = [t[e]["clocks"]["ids_ns"]["same_mode_four"] for e in c.STEPS]
        self.assertEqual([v["delta"]["p50_ns"] for v in common], [-30, -1, 7])
        self.assertEqual([v["delta"]["p95_ns"] for v in common], [3, 20, 10])
        self.assertEqual(common[1]["absolute_drift"]["p95_ns"], 20)
        self.assertNotIn("over_1_5x", common[1])
        self.assertEqual(common[2]["over_1_5x"], ["c2rpqs/2"])
        self.assertEqual(t["on_same_mode_four"]["within_absolute_P_drift"], {"W1": 0, "W4": 1})
        self.assertEqual(t["W4"]["drop_family_native_four"]["c2rpqs"]["p50_ns"], 10)

    def test_missing_pair_bounds_cover_all_completions(self):
        # The first pair is known but clipped. Each side lacks a different second or third clock.
        left, right = {"a": answer(6), "c": answer(1)}, {"a": answer(1), "b": answer(2)}
        bounds = c.envelope(left, right, ["a", "b", "c"], horizon=4)
        self.assertEqual(bounds["unknown_pairs"], 2)
        attainable = [c.stats([-2, 3-x, y-2]) for x, y in product(range(5), repeat=2)]
        for k in ("p50_ns", "p95_ns", "p99_ns", "sum_ns"):
            self.assertEqual(bounds["lower"][k], min(v[k] for v in attainable))
            self.assertEqual(bounds["upper"][k], max(v[k] for v in attainable))

    def test_conflicts_and_missing_suffix_hold_timing(self):
        for conflict in ("blank", "ungraded", "count", "missing"):
            keys, primary, runs, flags, metadata = fixture()
            rows = runs["W4/X-ids"]
            with self.subTest(conflict=conflict):
                if conflict == "blank":
                    rows[keys[0]]["blank_nodes"] = 1
                elif conflict == "ungraded":
                    rows[keys[-1]]["typed"][1] = "different"
                elif conflict == "count":
                    rows[keys[-1]] = dict(status="oversized_rows", id_rows=5)
                else:
                    del rows[keys[-1]]
                doc, table = c.analyze(keys, primary, runs, flags, metadata)
                self.assertTrue(doc["review"])
                self.assertTrue(any(doc["conflicts"].values()))
                self.assertEqual(len(table.splitlines()), 7)
                self.assertTrue(all(m["timing"] is None for m in doc["modes"].values()))
                self.assertNotIn(b"## Paired changes", c.review(doc))

    def test_schedule_reference_and_clock(self):
        rows = [dict(case=k, mode="ids") for k in ("b", "a")]
        with self.assertRaises(ValueError):
            c.schedule(rows, ["a", "b"], "ids")
        with self.assertRaises(ValueError):
            c.schedule(rows, ["b", "a"], "http")
        for field, value in (("reference", "unverified"), ("wall_ns", 0), ("ids_ns", True)):
            args = fixture()
            args[2]["W4/X-ids"][args[0][0]][field] = value
            with self.assertRaises(ValueError):
                c.analyze(*args)

    def test_repeat_requires_identical_worker_and_treatment(self):
        one = dict(slots={"P-http": dict(source_revision="source", worker_sha256="worker")},
                   requested={"P": dict(physical={"chain": "paid-pivots"}, crj_anchor="frontier", crj="meeting")})
        cfg = dict(suite="full", source_revision="source", binaries={"http": "worker"}, reference_sha256=c.V3,
                   isolate_policies=True, phase="timing", collector_sha256=c.W4_COLLECTOR,
                   requested=dict(chain="paid-pivots", anchor="frontier", crj="meeting", **dict.fromkeys(c.EXTRA)))
        c.identity("P-http", cfg, one)
        for key, value in (("binaries", {"http": "other"}), ("source_revision", "different"),
                           ("phase", "diagnostic"), ("requested", dict(cfg["requested"], disjoint="1"))):
            mutated = deepcopy(cfg)
            mutated[key] = value
            with self.assertRaises(ValueError):
                c.identity("P-http", mutated, one)


if __name__ == "__main__":
    unittest.main()
