"""In-memory schema tests. No measurements or result files are produced."""
import argparse
import copy
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import verify as v


def synthetic():
    # Deliberately incompatible with the published results, even for the controls.
    expected = {key: [3, str(i) * 64] for i, key in enumerate(v.ORDER)}
    rows = [dict(case=key, status="match", typed=pair.copy(), counters=[1, 0, 0, 2],
                 structure=dict(distinct=2, maximum=2, literal_occurrences=0))
            for key, pair in expected.items()]
    expected[v.ORDER[3]][0] = 10782
    rows[3].update(typed=expected[v.ORDER[3]].copy(),
                   structure=dict(distinct=6553, maximum=28, literal_occurrences=10782))
    panel = dict(profile="augmented", graph_triples=v.TRIPLES, timeout_s=1800, integrity=True,
                 controls_passed=True, qualified=list(v.TARGETS), records=rows)
    return expected, panel


def fail(panel, i, status):
    panel["records"][i] = dict(case=v.ORDER[i], status=status)


class Schema(unittest.TestCase):
    def setUp(self):
        self.refs, self.data = synthetic()

    def grade(self):
        return v.verify_followup(self.data, self.refs)

    def test_separation(self):
        self.assertEqual(self.grade(), list(v.TARGETS))
        published = v.history(repository)
        self.assertEqual(set(published), set(v.PANEL) | {v.ORDER[0]})
        self.assertEqual(sum(published[k][0] for k in v.HISTORICAL), 10079)
        with self.assertRaises(ValueError):
            v.verify_followup(self.data, published)

    def test_targets_graded_separately(self):
        fail(self.data, 2, "timeout")
        with self.assertRaises(ValueError):
            self.grade()
        self.data["qualified"] = [v.ORDER[3]]
        self.assertEqual(self.grade(), [v.ORDER[3]])
        fail(self.data, 3, "missing_output")
        self.data["qualified"] = []
        self.assertEqual(self.grade(), [])
        self.data["records"][2]["typed"] = self.refs[v.ORDER[2]]
        with self.assertRaises(ValueError):
            self.grade()

    def test_control_stops_capture(self):
        for i in (0, 1):
            with self.subTest(control=i):
                self.refs, self.data = synthetic()
                fail(self.data, i, "mismatch")
                self.data.update(qualified=[], controls_passed=False)
                with self.assertRaises(ValueError):
                    self.grade()
                for j in range(i + 1, 4):
                    fail(self.data, j, "unissued")
                self.assertEqual(self.grade(), [])

    def test_identity(self):
        for name, value in (("integrity", 1), ("profile", "reduced"), ("graph_triples", 1),
                            ("timeout_s", 900), ("controls_passed", 1),
                            ("qualified", list(reversed(v.TARGETS))), ("unexpected", False)):
            with self.subTest(field=name), self.assertRaises(ValueError):
                v.verify_followup(dict(self.data, **{name: value}), self.refs)
        for bad in (self.data["records"][:-1], self.data["records"][::-1]):
            with self.assertRaises(ValueError):
                v.verify_followup(dict(self.data, records=bad), self.refs)
        with self.assertRaises(ValueError):
            v.decode(b'{"integrity":true,"integrity":false}')

    def test_success_record(self):
        for key, value in (("typed", [3, "f"*64]), ("typed", [False, "2"*64]),
                           ("counters", [0, 0, 100, 100]), ("counters", [True, 0, 1, 2]),
                           ("counters", [1, 2, 3]), ("counters", [1, -1, 0, 0]), ("extra", 1)):
            panel = copy.deepcopy(self.data)
            panel["records"][2][key] = value
            with self.subTest(field=key, value=value), self.assertRaises(ValueError):
                v.verify_followup(panel, self.refs)

    def test_impossible_shape(self):
        for key, value in (("maximum", 1), ("distinct", 3), ("distinct", 0), ("maximum", True),
                           ("literal_occurrences", 7), ("literal_occurrences", -1)):
            panel = copy.deepcopy(self.data)
            panel["records"][2]["structure"][key] = value
            with self.subTest(field=key, value=value), self.assertRaises(ValueError):
                v.verify_followup(panel, self.refs)


class Extension(unittest.TestCase):
    def setUp(self):
        self.refs, self.later = synthetic()
        self.first = copy.deepcopy(self.later)
        self.later["timeout_s"] = 10800
        fail(self.first, 3, "timeout")
        self.first["qualified"] = [v.ORDER[2]]
        for key in v.HISTORICAL:
            self.refs.setdefault(key, [3, "f" * 64])

    def replay(self):
        return v.reconcile(self.refs, self.first, self.later)

    def test_optional_paths(self):
        # Simulate files through the same directory entry point. No files are written.
        docs = {"extension.json": self.later}
        with patch.object(v, "history", return_value=self.refs), \
             patch.object(v, "receipt", side_effect=lambda path: docs.get(path.name)):
            with self.assertRaises(ValueError):
                v.verify()
            docs["followup.json"] = self.first
            self.assertEqual(v.verify()["direct_queries"], 6)
            del docs["extension.json"]
            self.assertEqual(v.verify()["direct_queries"], 5)
            del docs["followup.json"]
            self.assertEqual(v.verify()["direct_queries"], 4)

    def test_unique_union_and_preserved_failures(self):
        for reason in ("timeout", "exchange_deadline"):
            fail(self.first, 3, reason)
            before = v.reconcile(self.refs, self.first)
            self.assertEqual(before["direct_queries"], 5)
            after = self.replay()
            self.assertEqual(after["direct_queries"], 6)
            self.assertEqual(after["direct_rows"], sum(self.refs[k][0] for k in v.PANEL))
            self.assertEqual(after["followup"]["outcomes"][v.ORDER[3]], reason)
            self.assertEqual(after["extension"]["outcomes"][v.ORDER[3]], "match")
            self.assertNotIn(v.ORDER[0], after["covered"])

    def test_missing_or_ineligible_parent(self):
        with self.assertRaises(ValueError):
            v.reconcile(self.refs, None, self.later)
        for status in ("match", "mismatch", "startup_deadline", "missing_output", "error"):
            _, first = synthetic()
            if status != "match":
                fail(first, 3, status)
                first["qualified"] = [v.ORDER[2]]
            with self.subTest(status=status), self.assertRaises(ValueError):
                v.reconcile(self.refs, first, self.later)
        fail(self.first, 2, "timeout")
        self.first["qualified"] = []
        with self.assertRaises(ValueError):
            self.replay()

    def test_deadline_order_and_integrity(self):
        for field, value in (("timeout_s", 1800), ("timeout_s", 10801), ("timeout_s", 10800.0),
                             ("integrity", False), ("graph_triples", 123), ("profile", "direct"),
                             ("records", self.later["records"][::-1]), ("records", self.later["records"][2:])):
            with self.subTest(field=field), self.assertRaises(ValueError):
                v.reconcile(self.refs, self.first, dict(self.later, **{field:value}))
        for field, value in (("timeout_s", 10800), ("integrity", False)):
            with self.assertRaises(ValueError):
                v.reconcile(self.refs, dict(self.first, **{field:value}), self.later)

    def test_repeated_failure(self):
        for status in ("timeout", "mismatch", "reader_disagreement"):
            fail(self.later, 2, status)
            self.later["qualified"] = [v.ORDER[3]]
            output = self.replay()
            self.assertEqual(output["extension"]["outcomes"][v.ORDER[2]], status)
            self.assertEqual(v.ORDER[2] in output["covered"], status == "timeout")
            self.assertIn(v.ORDER[3], output["covered"])
        fail(self.later, 3, "timeout")
        self.later["qualified"] = []
        self.assertEqual(self.replay()["direct_queries"], 4)
        self.later["qualified"] = [v.ORDER[2]]
        with self.assertRaises(ValueError):
            self.replay()

    def test_failed_controls(self):
        for i in range(2):
            _, later = synthetic()
            later.update(timeout_s=10800, controls_passed=False, qualified=[])
            fail(later, i, "mismatch")
            with self.assertRaises(ValueError):
                v.reconcile(self.refs, self.first, later)
            for j in range(i + 1, 4):
                fail(later, j, "unissued")
            result = v.reconcile(self.refs, self.first, later)
            self.assertEqual(result["direct_queries"], 5)
            self.assertNotIn(v.ORDER[3], result["covered"])

    def test_structure_and_repetition(self):
        for k, n in (("distinct", 6554), ("maximum", 27)):
            panel = copy.deepcopy(self.later)
            panel["records"][3]["structure"][k] = n
            with self.assertRaises(ValueError):
                v.reconcile(self.refs, self.first, panel)
        self.later["records"][2]["structure"]["literal_occurrences"] += 1
        with self.assertRaises(ValueError):
            self.replay()


repository = v.REPO

if __name__ == "__main__":
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--repo", type=Path, default=repository)
    args, remaining = parser.parse_known_args()
    repository = args.repo
    unittest.main(argv=[sys.argv[0], *remaining])
