"""Contract tests with synthetic replies. No CLI, Java, store or network dependency."""

from collections import Counter
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import optional_check as check
import capture
from probes import cases, literal, source


def reply(case, rows=None):
    return check.encode(dict(head=dict(vars=case.variables),
                             results=dict(bindings=case.rows if rows is None else rows)))


class Optional(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.probes = cases()

    def test_shape_and_expected_counts(self):
        self.assertEqual(len(set(source().splitlines())), 41)
        self.assertEqual(Counter(c.kind for c in self.probes.values()),
                         {"bag": 13, "encounter": 5, "lexical": 1, "range": 1})
        self.assertEqual([len(self.probes[k].rows) for k in
                          ("i-inner-bag", "d-outer-bag", "miss-bag", "blank-bag", "tie-bag")],
                         [6, 30, 14, 12, 16])
        self.assertNotIn("s", self.probes["checked-range"].rows[0])
        self.assertEqual(self.probes["nested-fold"].rows[0]["weighted"], literal(35))

    def test_blank_key_classes_survive_renaming_but_not_merging(self):
        for name in ("blank-bag", "blank-count"):
            case = self.probes[name]
            rows = check.parse(reply(case))["results"]["bindings"][::-1]
            for row in rows:
                key = row["k"]
                key["value"] = {"a": "4", "b": "2", "c": "3", "d": "1"}[key["value"]]
            self.assertEqual(check.signature(reply(case, rows), True), check.expected(case))
            for row in rows:
                if row["k"]["value"] == "3":
                    row["k"]["value"] = "1"
            self.assertNotEqual(check.signature(reply(case, rows), True), check.expected(case))
            del rows[0]["k"]
            with self.assertRaises(ValueError):
                check.signature(reply(case, rows), True)

    def test_strict_term_identity_unbound_and_duplicate_rows(self):
        for name in ("tie-bag", "i-outer-bag", "miss-bag"):
            case = self.probes[name]
            self.assertNotEqual(check.signature(reply(case, case.rows[1:]), False), check.expected(case))
        case = self.probes["tie-bag"]
        rows = [dict(row, v=literal(1)) for row in case.rows]
        self.assertNotEqual(check.signature(reply(case, rows), False), check.expected(case))
        case = self.probes["checked-range"]
        self.assertNotEqual(check.signature(reply(case, [dict(case.rows[0], s=literal(0))]), False),
                            check.expected(case))

    def test_derived_int_stays_distinct_and_obeys_its_range(self):
        case = self.probes["tie-groups"]
        rows = [dict(row, v=literal(1)) if row["v"] == literal(1, "int") else row for row in case.rows]
        self.assertNotEqual(check.signature(reply(case, rows), False), check.expected(case))
        for bound in (-(1 << 31), (1 << 31) - 1):
            self.assertTrue(check.answer_term(literal(bound, "int")))
        for invalid in (-(1 << 31) - 1, 1 << 31, "++1"):
            self.assertFalse(check.answer_term(literal(invalid, "int")))

    def test_raw_replies_keep_wrong_missing_and_invalid_separate(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "inputs"
            check.materialize(root, self.probes)
            folder = root / "raw"
            folder.mkdir()
            path = folder / "nested-keys.json"
            path.write_bytes(reply(self.probes["nested-weight"]))
            (folder / "blank-bag.json").write_bytes(b"{")
            results = check.observe(folder, self.probes)["answers"]
            self.assertEqual(results["nested-keys"]["strict"], "different")
            self.assertEqual(results["blank-bag"]["status"], "invalid")
            self.assertEqual(results["tie-bag"]["status"], "missing")
            (root / "tie-bag.rq").write_bytes(b"changed")
            with self.assertRaises(ValueError):
                check.observe(folder, self.probes)

    def test_mock_collection_never_promotes_failed_stdout(self):
        by_text = {case.query.decode(): key for key, case in self.probes.items()}

        def run(args, **kwargs):
            if args[1] != "query":
                return subprocess.CompletedProcess(args, 0)
            key = by_text[args[3]]
            kwargs["stdout"].write(reply(self.probes[key]))
            if key == "miss-bag":
                raise subprocess.TimeoutExpired(args, 6)
            return subprocess.CompletedProcess(args, int(key == "tie-bag"))

        with tempfile.TemporaryDirectory() as tmp, patch.object(subprocess, "run", side_effect=run):
            root = Path(tmp) / "inputs"
            binary = Path(tmp) / "fake"
            binary.write_bytes(b"placeholder")
            check.materialize(root, self.probes)
            self.assertEqual(capture.collect(root, "arm", binary, "a" * 40, "source"), 1)
            report = check.observe(root / "arm", self.probes)
            answers = report["answers"]
            self.assertNotIn(tmp.encode(), check.encode(report))
            self.assertEqual(answers["miss-bag"]["status"], "timeout")
            self.assertEqual(answers["tie-bag"]["status"], "error")
            self.assertEqual(Counter(r["strict"] for r in answers.values()), {"incomplete": 2, "match": 18})
            (root / "arm" / "blank-count.json").write_bytes(b"{}")
            with self.assertRaises(ValueError):
                check.observe(root / "arm", self.probes)
