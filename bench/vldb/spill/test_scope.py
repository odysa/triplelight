"""Independent structural controls for the two projection-order sessions."""
import json
import unittest

from .scope_compare import sessions
from .scope_report import FIELDS, ROOT, capture, records


class ProjectionReceipts(unittest.TestCase):
    def test_both_sessions_match_the_preregistered_panel(self):
        summary = sessions()
        self.assertEqual(summary, json.loads((ROOT/"scope-comparison.json").read_text()))
        self.assertEqual(set(summary["repeated_differences"]), {"admitted", "peak_reserved"})
        for run in summary["sessions"].values():
            self.assertEqual(run["matched_successes"], 122)
            self.assertEqual(run["paired"]["outer_to_inner"]["input_bytes"],
                             {"higher": 0, "tied": 16, "lower": 106})
            self.assertEqual(run["orders"]["count"]["max_held_over_pair"], "11519/16639")

    def test_missing_or_duplicated_rows_are_rejected(self):
        lines = (ROOT/"scope.tsv").read_text().splitlines()
        for bad in (lines[:-1], lines+[lines[1]], [lines[0], lines[2], *lines[2:]]):
            with self.assertRaises(ValueError):
                list(records("\n".join(bad)))
        with self.assertRaises(ValueError):
            capture("scope-check 1 2")

    def test_bad_row_payloads_are_rejected(self):
        lines = (ROOT/"scope.tsv").read_text().splitlines()
        for key, index, value in [
            ("typed", 1, "0"), ("joins", 1, "1"), ("dirty", 2, "1"),
            ("input_bytes", 3, "0"), ("held_rows", 4, "1"),
            ("reserved", 1, "1"), ("written", 1, "128"), ("sequence", 1, "0"),
            ("peak_reserved", 1, "-1"), ("admitted", 1, str(2**64)),
            ("materialized", 1, "13"), ("status", 1, "memory_limit"),
        ]:
            row = lines[index].split("\t")
            row[FIELDS.index(key)] = value
            modified = lines[:index]+["\t".join(row)]+lines[index+1:]
            with self.subTest(key=key), self.assertRaises(ValueError):
                list(records("\n".join(modified)))


if __name__ == "__main__":
    unittest.main()
