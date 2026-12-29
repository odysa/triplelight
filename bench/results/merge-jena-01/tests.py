"""Mutation checks. Change loaded evidence in memory, after file authentication."""

import argparse
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import verify as v

results = v.ROOT.parent


class TestComparison(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.queries, cls.answers = v.reference()
        cls.inputs = v.load(results)
        cls.raw = v.capture_file("answers/feature7.srj")

    def test_formatting_is_irrelevant(self):
        raw = v.wire(v.decode(self.raw))
        self.assertNotEqual(raw, self.raw)
        self.assertEqual(
            v.grade(raw, self.answers["feature7"]),
            v.grade(self.raw, self.answers["feature7"]),
        )

    def test_typed_ordered_comparison(self):
        for change in (
            lambda rows: rows.reverse(),
            lambda rows: rows.pop(),
            lambda rows: rows.append(rows[0]),
            lambda rows: rows[0].pop("country"),
            lambda rows: rows[0].update(extra=rows[0]["country"]),
            lambda rows: rows[0]["country"].update(type="literal"),
            lambda rows: rows[0]["country"].update(value=rows[1]["country"]["value"]),
            lambda rows: rows[0]["makers"].update(value="0275"),
            lambda rows: rows[0]["makers"].update(value=275),
            lambda rows: rows[0]["products"].update(value="21999"),
            lambda rows: rows[0]["products"].update(
                datatype="http://www.w3.org/2001/XMLSchema#decimal"
            ),
            lambda rows: rows[0]["products"].pop("datatype"),
            lambda rows: rows[0]["products"].update(lang="en"),
        ):
            with self.subTest(line=change.__code__.co_firstlineno):
                obj = v.decode(self.raw)
                change(obj["results"]["bindings"])
                with self.assertRaises(ValueError):
                    v.grade(v.wire(obj), self.answers["feature7"])

    def test_invalid_envelope(self):
        obj = v.decode(self.raw)
        obj["head"]["vars"].reverse()
        for bad in [
            v.wire(obj),
            b"{}",
            b"\xff",
            b'{"x":NaN}',
            b'{"x":{"k":0,"k":1}}',
            self.raw + b" {}",
            b" " * 65537,
        ]:
            with self.assertRaises(ValueError):
                v.result(bad)

    def test_capture(self):
        original = v.capture_file
        for filename, old, new in [
            ("exit.tsv", b"java\t0", b"java\t9"),
            ("ledger.tsv", b"\tok\t", b"\ttimeout\t"),
            ("answers/feature7.srj", b"22000", b"22001"),
        ]:

            def damage(name):
                data = original(name)
                return data.replace(old, new) if name == filename else data

            with patch.object(v, "capture_file", damage), self.assertRaises(ValueError):
                v.reference()

    def test_query(self):
        inputs = self.inputs[v.REQUEST].copy()
        inputs["acquire/queries/types4.rq"] += b" # drift"
        with self.assertRaisesRegex(ValueError, "query bytes"):
            v.evaluate(v.REQUEST, inputs, self.queries, self.answers)

    def test_calls(self):
        for study, column, replacement, why in (
            (v.REQUEST, "worker", "timeout", "call status"),
            (v.REQUEST, "response", "error", "call status"),
            (v.REQUEST, "body", "f" * 64, "session identity"),
            (v.REQUEST, "ordered", "0" * 64, "result digests"),
            (v.REQUEST, "bag", "0" * 64, "result digests"),
            (v.CROSS, "choice", "F", "session identity|frame"),
            (v.CROSS, "frame_sha256", "0" * 64, "frame"),
            (v.CAPACITY, "request_sha256", "0" * 64, "frame"),
        ):
            with self.subTest(column=column):
                files = self.inputs[study].copy()
                fields = files["calls.tsv"].decode().splitlines()
                row = fields[1].split("\t")
                row[fields[0].split("\t").index(column)] = replacement
                fields[1] = "\t".join(row)
                files["calls.tsv"] = ("\n".join(fields) + "\n").encode()
                with self.assertRaisesRegex(ValueError, why):
                    v.evaluate(study, files, self.queries, self.answers)

    def test_body(self):
        files = self.inputs[v.CAPACITY].copy()
        files["evidence/answers/types4.json"] += b" "
        with self.assertRaisesRegex(ValueError, "body commitment"):
            v.evaluate(v.CAPACITY, files, self.queries, self.answers)

    def test_coverage(self):
        for change, why in (
            ("omit", "unmatched receipt"),
            ("reuse", "reused assignment"),
        ):
            files = self.inputs[v.REQUEST].copy()
            lines = files["calls.tsv"].splitlines(keepends=True)
            if change == "omit":
                lines.pop()
            else:
                lines[2] = lines[1]
            files["calls.tsv"] = b"".join(lines)
            with self.assertRaisesRegex(ValueError, why):
                v.evaluate(v.REQUEST, files, self.queries, self.answers)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--results", type=Path, default=v.ROOT.parent)
    parser.add_argument("--answers", type=Path)
    results = parser.parse_args().results
    unittest.main(argv=[sys.argv[0], "-q"])
