"""Small offline tests. Every subprocess call in the optional collector is mocked."""

from fractions import Fraction
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import rerun
import wide_check as wc


def answer(value="1", kind="integer", count=1):
    term = dict(type="literal", datatype=wc.XSD + kind, value=value)
    return json.dumps(dict(head=dict(vars=["a"]), results=dict(bindings=[dict(a=term)] * count))).encode()


class Replay(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spec, cls.texts, cls.refs, cls.pairs = wc.frozen()

    def test_all_cases_and_losses(self):
        self.assertEqual((len(self.texts), len(self.refs), len(self.pairs)), (151, 151, 148))
        totals, details = wc.compare(self.refs, self.pairs, self.pairs)
        fields = "cases applied default_match wide_match gained lost different incomplete changed_fallback".split()
        self.assertEqual([[row[k] for k in fields] for row in totals.values()],
                         [[60, 60, 40, 60, 20, 0, 0, 0, 0], [60, 0, 0, 0, 0, 0, 60, 0, 0],
                          [28, 14, 14, 23, 9, 0, 5, 0, 0]])
        self.assertEqual({k for k, (_, state) in details.items() if state == "different" and not k.startswith("d-")},
                         {"mixed-decimal", "mixed-double", "arithmetic-overflow", "outside-i64", "outer"})

    def test_unregistered_copy_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ["registration.json", *self.spec["files"]]:
                (root / name).write_bytes((wc.HERE / name).read_bytes())
            with (root / "cases.tsv").open("ab") as stream:
                stream.write(b"unregistered\n")
            with patch.object(wc, "HERE", root), self.assertRaisesRegex(ValueError, "changed cases.tsv"):
                wc.frozen()

    def test_distinguish_losses_from_incomplete_and_changed_fallback(self):
        changed = self.pairs.copy()
        changed["simple-decimal"] = self.refs["simple-decimal"], self.refs["empty"], "fallback-type"
        changed["integer"] = self.refs["integer"], None, "error"
        totals, details = wc.compare(self.refs, self.pairs, changed)
        self.assertEqual(details["simple-decimal"][1], "lost")
        self.assertEqual(details["integer"][1], "incomplete")
        self.assertEqual(totals["extra"]["changed_fallback"], 1)
        self.assertEqual(totals["extra"]["changed"], 2)

    def test_exact_divisions_are_separate_from_the_aggregate_pairs(self):
        for key, n in wc.DIVISION.items():
            self.assertNotIn(key, self.pairs)
            # The exact quotient is strictly halfway between two scale-24 values.
            q = Fraction(n, 2**25)
            self.assertEqual((q * 10**24) % 1, Fraction(1, 2))
            spelling = ("-" if n < 0 else "") + f"0.{int(abs(q) * 10**25):025d}"
            self.assertEqual(self.refs[key], wc.signature(answer(spelling, "decimal")))

    def test_signatures_keep_spelling_types_and_duplicate_rows(self):
        values = [answer(), answer("01"), answer("1", "decimal"), answer(count=2)]
        self.assertEqual(len({tuple(wc.signature(raw)) for raw in values}), 4)
        with self.assertRaisesRegex(ValueError, "duplicate field"):
            wc.signature(answer().replace(b'"value":', b'"value":"2","value":'))
        with self.assertRaises(ValueError):
            wc.signature(answer("invalid"))

    def test_missing_jena_and_mutated_input_fail_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "inputs"
            wc.fixture.materialize(root, self.texts)
            (root / "jena").mkdir()
            with self.assertRaisesRegex(ValueError, "incomplete Jena"):
                wc.check_jena(root / "jena", self.texts, self.refs)
            (root / "tie-odd.rq").write_text("SELECT * {}")
            with self.assertRaisesRegex(ValueError, "different SELECTs"):
                wc.fixture.check_inputs(root, self.texts)

    def test_fresh_jena_is_checked_against_exact_spelling(self):
        texts = {"one": self.texts["avg-alone"]}
        expected = {"one": wc.signature(answer("1.0", "decimal"))}
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "inputs"
            wc.fixture.materialize(root, texts)
            folder = root / "jena"
            folder.mkdir()
            path = folder / "one.json"
            path.write_bytes(answer("1.0", "decimal"))
            wc.check_jena(folder, texts, expected)
            path.write_bytes(answer("1.00", "decimal"))
            with self.assertRaisesRegex(ValueError, "changed Jena"):
                wc.check_jena(folder, texts, expected)

    def test_one_paired_capture_and_tampering(self):
        raw = answer()
        spec = dict(self.spec, engine=dict(self.spec["engine"], image_sha256={"MANIFEST": wc.digest(b"x")}))
        texts = {"integer": self.texts["integer"]}
        pairs = {"integer": (wc.signature(raw), wc.signature(raw), "applied")}

        def run(command, **options):
            if command[1] == "build-disk":
                command[3].mkdir()
                (command[3] / "MANIFEST").write_bytes(b"x")
            diagnostic = "--wide-integer-aggregates" in command
            label = b"wide-integer-aggregates=applied\n" if diagnostic else b""
            return subprocess.CompletedProcess(command, 0, raw, label)

        with tempfile.TemporaryDirectory() as tmp, patch.object(wc, "frozen", return_value=(spec, texts, {}, pairs)), \
                patch.object(subprocess, "run", side_effect=run) as calls:
            root = Path(tmp) / "fresh"
            binary = Path(tmp) / "placeholder"
            binary.write_bytes(b"no executable")
            self.assertEqual(rerun.collect(root, binary, "a" * 40), 0)
            self.assertEqual(calls.call_count, 4)
            self.assertNotIn(tmp, (root / "receipt.json").read_text())
            path = root / "diagnostic/integer.json"
            path.write_bytes(answer("2"))
            with self.assertRaisesRegex(ValueError, "changed diagnostic"):
                wc.check_capture(root, spec, texts, pairs.keys())
            # A malformed but correctly hashed response cannot become a match.
            path.write_bytes(b"{}")
            receipt = root / "receipt.json"
            meta = wc.parse(receipt.read_bytes())
            meta["cases"]["integer"]["diagnostic"][1] = wc.digest(b"{}")
            receipt.write_text(json.dumps(meta))
            replay = wc.check_capture(root, spec, texts, pairs.keys())
            self.assertIsNone(replay["integer"][1])
            path.unlink()
            with self.assertRaisesRegex(ValueError, "incomplete diagnostic"):
                wc.check_capture(root, spec, texts, pairs.keys())

    def test_refuse_missing_duplicate_or_failed_decisions_even_with_valid_stdout(self):
        msg = b"wide-integer-aggregates=applied\n"
        for code, stderr, expected in ((0, b"", "invalid-decision"), (0, msg * 2, "invalid-decision"),
                                       (1, msg, "error")):
            result = subprocess.CompletedProcess([], code, answer(), stderr)
            with patch.object(subprocess, "run", return_value=result):
                self.assertEqual(rerun.query([], {}, 1, "diagnostic")[0], expected)
        with patch.object(subprocess, "run", side_effect=subprocess.TimeoutExpired([], 1, output=answer())):
            self.assertEqual(rerun.query([], {}, 1, "diagnostic"), ("timeout", answer()))
