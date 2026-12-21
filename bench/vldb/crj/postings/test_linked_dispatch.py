import json
import unittest

from . import linked_dispatch as audit
from . import linked_model, linked_planted


class LinkedReplay(unittest.TestCase):
    def ledger(self):
        return audit.read_ledger(audit.DIRECTORY / "runs.jsonl")

    def test_dense_inversion_is_weighted_by_rows_and_keeps_duplicate_bindings(self):
        planted = json.loads((audit.DIRECTORY / "planted.json").read_bytes())
        result = linked_planted.verify(planted)
        self.assertEqual(result["attempts"], 36)
        self.assertEqual(result["minority"]["dominant"]["marked_rows"], 16)
        self.assertEqual(result["minority"]["dominant"]["retained_rows"], 4096)
        heavy = next(r for r in planted["runs"] if r["policy"] == "minority4" and r["id"] == "dominant")
        heavy["stats"].update(complement=False, marked_rows=4096)
        with self.assertRaises(ValueError):
            linked_planted.verify(planted)

    def test_layouts_exercise_the_same_ten_inputs(self):
        summary = audit.verify(self.ledger())
        self.assertEqual(summary["attempts"], 84)
        for mode, values in summary["cohort"].items():
            self.assertEqual(values["ok"], 10)
            self.assertEqual(values["answers"], 732075)
            self.assertEqual(values["retained_rows"], sum(summary["retained"].values()))
            self.assertEqual(summary["repeat"][mode]["ok"], 2)
        for mode in audit.PRESSURE:
            trial = summary["pressure"][mode]
            self.assertEqual(trial["ok"], 3)
            self.assertEqual(trial["timeout"], 1)

    def test_corruption_cannot_hide_in_total_marks_or_projected_answers(self):
        for field in ("marked_rows", "retained_rows", "complement", "ordered_raw", "start", "typed"):
            data = self.ledger()
            row = next(r for r in data["runs"] if r["policy"] == "minority4" and r["id"] == audit.PREFIX)
            row[field] = {"complement": not row["complement"], "ordered_raw": "0"*64,
                          "typed": [row["typed"][0], "0"*64]}.get(field, 0)
            with self.assertRaises(ValueError):
                audit.verify(data)

    def test_refusals_and_quiescence_cannot_be_omitted(self):
        for change in (dict(reserved_bytes=1), dict(refusals=0, refused_bytes=0),
                       dict(peak_reserved_bytes=1), dict(request=2)):
            data = self.ledger()
            failed = next(r for r in data["runs"] if r["fallback"])
            failed["memory"].update(change)
            with self.assertRaises(ValueError):
                audit.verify(data)
        data = self.ledger()
        data["runs"] = [row for row in data["runs"] if row["status"] == "ok"]
        with self.assertRaises(ValueError):
            audit.verify(data)

    def test_grounded_filter_cannot_reuse_final_cardinality_as_prefix(self):
        record = json.loads((audit.DIRECTORY / "prefix.json").read_bytes())
        expected = audit.expected_survivors(record)
        self.assertGreater(expected[audit.PREFIX], audit.reference()["answers"][audit.PREFIX][0])
        record["query_sha256"][audit.PREFIX] = record["original_sha256"]
        with self.assertRaises(ValueError):
            audit.expected_survivors(record)

    def test_tie_keeps_the_positive_side_and_dense_inputs_invert(self):
        for n, p in ((13, 1), (12, 6), (13, 11), (14, 13)):
            row = dict(policy="minority4", counters=dict(rows=n, pairs=2),
                       retained_rows=p, marked_rows=min(p, n-p), complement=2*p > n)
            audit.check_masks(row, p, 1)
            row["complement"] = not row["complement"]
            with self.assertRaises(ValueError):
                audit.check_masks(row, p, 1)

    def test_model_checks_the_prefix_counterexample_with_exhaustive_verdicts(self):
        short = linked_model.report(3)
        self.assertEqual(short["assignments"], 1 + 2 + 6 + 22)
        self.assertEqual(short["negative"]["suffix"], [1, 32])
        self.assertEqual(short["negative"]["prefix"], [1])
