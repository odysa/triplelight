"""Offline rejection tests over the actual captured answers. Requires no JVM."""
from collections import Counter
from copy import deepcopy
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

BASE = Path(__file__).resolve().parent
RECEIPTS = BASE / "receipts"
sys.path.insert(0, str(BASE))
import grade
import run

SOURCES = grade.parse((RECEIPTS / "inputs.json").read_bytes())
OBS = (RECEIPTS / "observations.jsonl").read_bytes()
CONTEXT = grade.parse((RECEIPTS / "context.json").read_bytes())


class Grading(unittest.TestCase):
    def test_replay_and_independent_totals(self):
        report = grade.replay(RECEIPTS)
        self.assertTrue(report["ok"], report["errors"])
        self.assertEqual(grade.encode(report), (RECEIPTS / "report.json").read_bytes())
        self.assertEqual(grade.sha((RECEIPTS / "java.stderr").read_bytes()), CONTEXT["stderr_sha256"])
        totals = {scale: Counter(triples=n) for scale, n in grade.SIZES.items()}
        for raw in OBS.splitlines():
            record = grade.parse(raw)
            if record["kind"] == "answer":
                tally = totals[record["scale"]]
                tally["queries"] += 1
                for row in record["body"]["results"]["bindings"]:
                    tally["rows"] += 1
                    tally.update(cell["type"] for cell in row.values())
        summary = grade.parse((RECEIPTS / "summary.json").read_bytes())
        self.assertEqual(totals, summary["scales"])
        self.assertEqual([{"attempt": 1, "checked": 32, "passed": 32, "grader_exit": 0,
                           "process_exit": 0, "observations_sha256": grade.sha(OBS)}],
                         summary["attempts"])

    def test_pinned_fixtures(self):
        for member in ("queries/q01_suffix1_head255.rq", "expected/q14_tail_count.json",
                       "geometry.json"):
            with self.subTest(member=member):
                docs = deepcopy(SOURCES)
                docs["full"][member] += " "
                with self.assertRaisesRegex(ValueError, "input manifest"):
                    grade.fixtures(docs)

    def test_mutations(self):
        def integer(r):
            return r["body"]["results"]["bindings"][0]["n"]

        def rows(r):
            return r["body"]["results"]["bindings"]

        changes = (
            (0, lambda r: r.update(jena="5.3.0"), "engine header"),
            (1, lambda r: r.update(sha256="1" * 64), "graph fingerprint"),
            (18, lambda r: r.update(triples=1_000_716), "cardinality"),
            (2, lambda r: r.update(query_sha256="0" * 64), "raw query"),
            (2, lambda r: r.update(rows=True), "reported row count"),
            (2, lambda r: integer(r).update(value="0512"), "lexical"),
            (2, lambda r: integer(r).update(value=512), "non-string"),
            (2, lambda r: integer(r).update(datatype=grade.INTEGER + "2"), "datatype"),
            (2, lambda r: integer(r).pop("datatype"), "literal fields"),
            (2, lambda r: integer(r).update({"xml:lang": "en"}), "literal fields"),
            (5, lambda r: rows(r)[0]["s"].update(type="bnode"), "literal fields"),
            (5, lambda r: rows(r)[0]["s"].update(datatype=grade.INTEGER), "URI fields"),
            (11, lambda r: rows(r).reverse(), "row order"),
            (11, lambda r: rows(r).__setitem__(1, rows(r)[0]), "multiplicity"),
            (14, lambda r: rows(r).pop(), "cardinality"),
            (16, lambda r: r["body"]["head"]["vars"].reverse(), "projection"),
            (16, lambda r: rows(r)[0].pop("o"), "binding fields"),
            (29, lambda r: r.update(id="q03_missing_pair"), "wrong case"),
            (34, lambda r: r.update(scale="small"), "wrong case"),
        )
        for slot, change, expected in changes:
            with self.subTest(slot=slot, expected=expected):
                stream = OBS.splitlines(keepends=True)
                record = grade.parse(stream[slot])
                change(record)
                stream[slot] = grade.encode(record)
                report = grade.evaluate(SOURCES, b"".join(stream))
                self.assertFalse(report["ok"])
                self.assertEqual(len(report["errors"]), 1)
                self.assertIn(expected, report["errors"][0][-1])

    def test_duplicate_keys_and_coverage(self):
        altered = OBS.replace(b'"value":"512"', b'"value":"512","value":"512"', 1)
        for stream in (altered, OBS + b"{}\n", b"\n".join(OBS.splitlines()[:-1]) + b"\n"):
            self.assertFalse(grade.evaluate(SOURCES, stream)["ok"])

    def test_wrong_runtime(self):
        for change in (dict(jar_count=38), dict(checked_after_run=False), dict(exit_code=1),
                       dict(flags=[]), dict(same_jdk=False)):
            with self.subTest(change=change), self.assertRaises(ValueError):
                grade.check_context({**CONTEXT, **change})

    def test_jar_drift_rejected_even_with_different_jdk(self):
        pins = grade.runtime()
        hashes = [sha for sha, _ in pins]
        hashes[0] = "0" * 64
        hashes[-1] = "1" * 64
        with (patch.object(Path, "is_file", return_value=True),
              patch.object(run.os, "access", return_value=True),
              patch.object(run, "file_hash", side_effect=hashes),
              self.assertRaisesRegex(ValueError, "wrong runtime digest")):
            run.resolve_tools(Path("."), Path("."), True)


if __name__ == "__main__":
    unittest.main()
