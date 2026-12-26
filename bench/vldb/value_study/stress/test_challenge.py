"""Offline challenge contracts. Database, Java and network activity are never required."""

import copy
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import challenge
import collect
import fixture
import folds


def cell(value, kind="double"):
    return dict(type="literal", datatype=folds.XSD + kind, value=value)


def result(*rows):
    doc = dict(head=dict(vars=["s"]), results=dict(bindings=list(rows)))
    return folds.bindings(json.dumps(doc).encode())


class Diagnostics(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.reg, cls.queries, cls.raw = fixture.registered()
        cls.report = challenge.report({})

    def test_frozen_strict_and_secondary_counts(self):
        report = self.report
        self.assertEqual(len(report["cases"]), 120)
        self.assertEqual(sum(c["inner_descending"] for c in report["cases"].values()), 8)
        self.assertEqual(self.raw["main"], self.raw["legacyU"])
        for pair, strict, signed in (("main-vs-U", 27, 27), ("jena-vs-main", 40, 44),
                                     ("jena-vs-U", 6, 58), ("main-vs-legacyU", 120, 120)):
            data = report["summary"][pair]
            self.assertEqual(data["strict"]["match"], strict)
            self.assertEqual(data["signed_exact"]["match"], signed)
            self.assertEqual(sum(data["strict"].values()), 120)
        delta = report["summary"]["main-vs-U"]
        self.assertEqual(delta["flags"]["unbound_changed"], 45)
        self.assertEqual(delta["flags"]["different_possible_folds"], 93)
        self.assertEqual(delta["ordered_inner"]["strict"], {"match": 8})
        self.assertEqual(report["summary"]["jena-vs-main"]["flags"]["decimal_precision"], 13)
        self.assertEqual(report["arms"]["U"]["observations"]["unbound_prefix_exposure"], 49)

    def test_checked_prefix_and_unavoidable_range_are_distinct(self):
        single = folds.envelope("i", 1)
        self.assertEqual(single["possible_sums"], {str(folds.MAX): 4, "overflow": 2})
        self.assertFalse(single["final_outside_i64"])
        self.assertEqual(single["descending_sum"], "overflow")
        multi = folds.shape("i-multi-sum")[3]
        self.assertEqual(multi["possible_sums"], {"overflow": 90})
        self.assertTrue(multi["final_outside_i64"])
        self.assertEqual(multi["exact_sum"], "18446744073709551614")
        self.assertEqual(folds.shape("i-multi-distinct")[3], single)
        self.assertEqual(folds.shape("d-one-group-expr")[1], "one-group")
        self.assertEqual(folds.envelope("d", 1)["possible_sums"], {"0": 4, "5": 2})
        self.assertEqual(folds.envelope("d", 2)["possible_sums"], {"0": 60, "5": 24, "10": 6})

    def test_exact_values_keep_sign_and_declared_precision(self):
        val = folds.numeric
        self.assertNotEqual(val(cell("-0.0")), val(cell("0.0")))
        self.assertNotEqual(val(cell("-5")), val(cell("+5")))
        self.assertNotEqual(val(cell("0.1")), val(cell("0.1", "decimal")))
        self.assertNotEqual(val(cell("0.1")), val(cell("0.1", "float")))
        self.assertEqual(val(cell("+1", "integer")), val(cell("1.0", "decimal")))
        self.assertIsNone(val(cell("1e999999")))
        self.assertIsNone(val(cell("NaN")))
        self.assertIsNone(val(cell("123x", "integer")))
        same = folds.compare(result({"s": cell("5")}), result({"s": cell("+5", "integer")}),
                             folds.envelope("d", 1))
        self.assertTrue(same["signed_exact"] and same["datatype_changed"])
        self.assertEqual(same["strict"], "different")

    def test_order_is_separate_from_unbound_and_multiplicity(self):
        model = folds.envelope("d", 1)
        a, b = {"s": cell("0")}, {}
        changed = folds.compare(result(a), result(b), model)
        self.assertTrue(changed["unbound_changed"])
        self.assertFalse(changed["signed_exact"])
        self.assertTrue(folds.compare(result(a, b), result(b, a), model)["result_order_only"])
        self.assertEqual(folds.compare(result(a), result(a, a), model)["strict"], "different")
        self.assertEqual(folds.compare(result(b), None, model)["strict"], "incomplete")

    def test_input_and_tool_drift(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "run"
            fixture.materialize(folder, self.queries)
            fixture.check_inputs(folder, self.queries)
            with self.assertRaises(FileExistsError):
                fixture.materialize(folder, self.queries)
            (folder / "i-direct-sum.rq").write_text("SELECT * {}")
            with self.assertRaises(ValueError):
                fixture.check_inputs(folder, self.queries)
            (folder / "empty.cp").write_text("unreviewed.jar\n")
            with self.assertRaises(ValueError):
                fixture.check_java(folder / "empty.cp", self.reg["jena"])
        with patch("fixture.PIN", "f" * 64), self.assertRaises(ValueError):
            fixture.registered()

    def test_partial_future_capture_and_replay(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "run"
            fixture.materialize(folder, self.queries)
            candidate = folder / "new"
            candidate.mkdir()
            (candidate / "i-direct-sum.json").write_bytes(self.raw["main"]["i-direct-sum"])
            (candidate / "d-direct-sum.json").write_bytes(b'{"head":0,"head":1}')
            item = challenge.attach(candidate, self.queries)
        report = challenge.report({"future": item})
        self.assertEqual(report["arms"]["future"]["statuses"], {"ok": 1, "invalid_body": 1, "missing": 118})
        self.assertEqual(report["summary"]["main-vs-future"]["strict"], {"match": 1, "incomplete": 119})
        self.assertEqual(challenge.check_report(challenge.encode(report)), report)
        report["summary"]["main-vs-future"]["strict"]["match"] = 120
        with self.assertRaises(ValueError):
            challenge.check_report(challenge.encode(report))
        bad = copy.deepcopy(item)
        bad["wires"]["i-direct-sum"] = "f" * 64
        with self.assertRaises(ValueError):
            challenge.decode_candidate(bad, self.queries)

    def test_mocked_capture_preserves_errors_and_uses_registered_cli(self):
        with tempfile.TemporaryDirectory() as tmp, patch("collect.subprocess.run") as run:
            folder = Path(tmp) / "run"
            fixture.materialize(folder, self.queries)
            binary = folder / "fake"
            binary.write_bytes(b"not executable")
            with self.assertRaises(ValueError):
                collect.collect(folder, "U", binary, None, None)
            run.assert_not_called()
            ok = subprocess.CompletedProcess([], 0)
            run.side_effect = [ok, ok, subprocess.TimeoutExpired([], 6), subprocess.CompletedProcess([], 1)] + [ok] * 118
            self.assertEqual(collect.collect(folder, "new", binary, "a" * 40, "source"), 1)
            args = run.call_args_list[0]
            self.assertEqual(args.args[0][-3:], self.reg["common"]["builder_flags"])
            self.assertEqual(args.kwargs["env"]["TL_VALUE_IDS"], "source")
            self.assertEqual(args.kwargs["env"]["TL_ADAPTIVE"], "stratified")
            item = challenge.attach(folder / "new", self.queries)
            statuses = challenge.decode_candidate(item, self.queries)
            self.assertEqual([s for s, _ in statuses.values()][:2], ["timeout", "error"])
            self.assertEqual(len(statuses), 120)


if __name__ == "__main__":
    unittest.main()
