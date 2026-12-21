"""Validate the separate three-SELECT verification without any measured terms or queries."""

from itertools import combinations_with_replacement
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from budget_report import FIELDS
from factor_compressed_receipts import read
from factor_diagnostic import encoded
from factor_hdt_blank import LIMITS, WORKER, capture, evaluate, pressure, reduce, schedule
from factor_hdt_capture import FREE, Selection
from factor_hdt_isomorphism import (BYTE_LIMIT, MAX_LABELS, compare, load, permutation)
from factor_panel import SCRATCH
from factor_scope import digest
from run import ISOLATED_BNODES, check_body
from test_protocol import body, iri

ROOT = Path(__file__).resolve().parents[2] / "results/optional-hdt-blank"
COLUMNS = ("key", "value")


def blank(label):
    return dict(type="bnode", value=str(label))


def literal(lexical, **meta):
    return dict(type="literal", value=lexical, **meta)


def check(left, right):
    return compare(body(COLUMNS, left), body(COLUMNS[::-1], right), COLUMNS, len(left), len(right))


class Equivalence(unittest.TestCase):
    def test_complete_multiset_relation(self):
        # Compare every pair of 0..3-row bags over six partial mappings.
        rows = [{"key": blank(k)} if role == 0 else {"key": blank(k), "value": blank(k)}
                for role in (0, 1) for k in range(3)]
        examples = []
        for n in range(4):
            for inputs in combinations_with_replacement(rows, n):
                raw = body(COLUMNS, inputs)
                token = check_body(raw, set(COLUMNS), 10, n, ISOLATED_BNODES)["typed"]
                examples.append((token, load(raw, COLUMNS, n)))
        self.assertEqual(len(examples), 84)
        for a, left in examples:
            for b, right in examples:
                self.assertEqual(permutation(left, right), "equal" if a == b else "different")

    def test_global_renaming_and_unbound_slots(self):
        original = [dict(key=blank(0), value=iri("same")), dict(key=blank(0)), dict(key=blank(1)), {}]
        shuffled = [{}, dict(key=blank(7)), dict(key=blank(5), value=iri("same")), dict(key=blank(5))]
        self.assertEqual(check(original, shuffled)["status"], "match")
        shuffled[1] = {"key": blank(5)}
        self.assertEqual(check(original, shuffled)["status"], "mismatch")
        shuffled[3] = {"key": blank(7)}
        self.assertEqual(check(original, shuffled)["status"], "match")
        shuffled[2] = {"key": blank(7), "value": iri("same")}
        self.assertEqual(check(original, shuffled)["status"], "match")
        shuffled[3] = {"key": blank(5)}
        self.assertEqual(check(original, shuffled)["status"], "mismatch")
        self.assertEqual(check(original, original + [original[1]])["status"], "mismatch")

    def test_ground_terms_remain_typed(self):
        cases = [(iri("a"), literal("urn:a")), (literal("a"), literal("a", **{"xml:lang": "fr"})),
                 (literal("01", datatype="urn:integer"), literal("1", datatype="urn:integer"))]
        for a, b in cases:
            x = [{"key": blank(0)}, {"value": a}]
            y = [{"key": blank(1)}, {"value": b}]
            self.assertEqual(check(x, y)["status"], "mismatch")
            x, y = [{"key": blank(0), "value": a}], [{"key": blank(1), "value": b}]
            self.assertEqual(check(x, y)["status"], "mismatch")
        with self.assertRaises(ValueError):
            check([{"key": {"type": "bnode", "value": ""}}], [])

    def test_multiple_blanks_and_limits_get_no_credit(self):
        left = [dict(key=blank(0), value=blank(1))]
        right = [dict(key=blank(3), value=blank(2))]
        result = check(left, right)
        self.assertEqual(result["permutation"], "equal")
        self.assertEqual(result["status"], "normalization_unsupported")
        many = [{"key": blank(n)} for n in range(MAX_LABELS + 1)]
        self.assertEqual(check(many, many)["status"], "permutation_limit")
        repeated = [{"key": blank(n % MAX_LABELS)} for n in range(50)]
        self.assertEqual(check(repeated, repeated)["status"], "permutation_limit")
        self.assertEqual(check([], [])["status"], "match")


class Controls(unittest.TestCase):
    def test_frozen_inputs(self):
        for name, sha in (("schedule", "088b49b64b1ebba842734b8d3795d682834f27a4cf85575d7964aa50299d051a"),
                          ("fixture", "cbc7685e6fe9d7a1d3db7e5df7bc6d765fd3ffae7a57657c6ecbc8e57e3bcfd7")):
            self.assertEqual(digest((ROOT / f"{name}.json").read_bytes()), sha)
        fixed = read(ROOT / "schedule.json")
        self.assertEqual((fixed["assignments"], fixed["worker"]), (3, WORKER))
        self.assertEqual(fixed["comparison"], ISOLATED_BNODES)

    def test_stopped_before_access(self):
        jobs = [Selection(bytes([i]), COLUMNS, "blank") for i in range(3)]
        frozen = schedule(jobs, "0" * 64)
        with TemporaryDirectory() as d:
            root = Path(d) / "archive"
            with patch("factor_hdt_blank.release", return_value=dict(revision=WORKER, sha256="0" * 64)):
                capture(root, jobs, frozen, None, None, 0)
            report = reduce(root, jobs, [(None, 0)] * 3, frozen)
            self.assertEqual(report["outcomes"], {"window": 3})
            self.assertIsNone(report["source"])
            self.assertFalse(report["matched"])
            self.assertEqual(report["permutation"], {"unavailable": 3})

    def test_tight_time_and_space(self):
        boundary = FREE + SCRATCH + BYTE_LIMIT
        with patch("factor_hdt_blank.time.time", return_value=1), patch("factor_hdt_blank.shutil.disk_usage") as disk:
            self.assertEqual(pressure(None, 451, 3), "window")
            disk.assert_not_called()
            disk.return_value = SimpleNamespace(free=boundary - 1)
            self.assertEqual(pressure(None, 452, 3), "space")
            disk.return_value = SimpleNamespace(free=boundary)
            self.assertIsNone(pressure(None, 452, 3))

    def test_record_validation_and_malformed_result(self):
        with TemporaryDirectory() as d:
            root = Path(d)
            budget = dict.fromkeys(FIELDS, 0)
            budget.update(request=1, v=1, limit_bytes=LIMITS["memory_mb"] << 20, saturated=False, force_rows=None)
            (root / "budget-1").write_bytes(encoded(budget).replace(b"\n", b" "))
            bag = root / "bag"
            rows = [{"key": blank("a")}]
            bag.write_bytes(body(COLUMNS, rows))
            raw = body(COLUMNS, [{"key": blank("b")}])
            (root / "answer").write_bytes(raw)
            packet = dict(reply=dict(status="ok", id_rows=1), body=digest(raw), shutdown="complete")
            self.assertEqual(evaluate(packet, root, COLUMNS, bag, 1)["status"], "match")
            packet["reply"]["id_rows"] = 2
            self.assertEqual(evaluate(packet, root, COLUMNS, bag, 1)["status"], "invalid_answer")
            (root / "answer").write_bytes(raw + b" ")
            with self.assertRaises(ValueError):
                evaluate(packet, root, COLUMNS, bag, 1)

    def test_first_window_is_closed_without_a_store(self):
        report = read(ROOT / "report.json")
        self.assertEqual(report["schedule"], digest((ROOT / "schedule.json").read_bytes()))
        self.assertEqual(report["worker"]["revision"], WORKER)
        self.assertEqual(report["outcomes"], {"window": 3})
        self.assertEqual(report["permutation"], {"unavailable": 3})
        self.assertIsNone(report["source"])
        self.assertEqual(report["matched"], {})
