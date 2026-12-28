"""Regression tests for failure accounting and strict answer support."""

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check


class Commitments(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.receipt = (check.ROOT / "indexed.tsv").read_text()
        cls.ref = check.json.loads(check.pinned(
            check.ROOT.parent.parent / "crj-reference/independent-v1.json", check.EARLIER))

    def test_complete_control(self):
        row = check.table(self.receipt, check.COLUMNS)[0]
        self.assertTrue(check.matching(row, self.ref))
        self.assertFalse(check.matching(dict(row, rows="8"), self.ref))
        self.assertFalse(check.matching(dict(row, typed_sha256="0"*64), self.ref))
        for change in [
            dict(wire_bytes="0"), dict(wire_bytes=str((512 << 20) + 1)),
            dict(forward="0", reverse="0"), dict(status="timeout"),
            dict(query_sha256="1"*64), dict(typed_sha256="not-a-digest"),
        ]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                check.matching(dict(row, **change), self.ref)

    def test_timeout(self):
        row = check.table(self.receipt, check.COLUMNS)[1]
        failure = dict.fromkeys(check.COLUMNS[3:], "-")
        failure.update(case=row["case"], query_sha256=row["query_sha256"], status="timeout")
        self.assertFalse(check.matching(failure, self.ref))
        with self.assertRaises(ValueError):
            check.matching(dict(failure, rows="0"), self.ref)

    def test_empty_bag(self):
        row = check.table(self.receipt, check.COLUMNS)[0]
        key = "c2rpqs/124"
        hypothetical = dict(row, case=key, query_sha256=self.ref["query_sha256"][key],
                            rows="0", typed_sha256=self.ref["answers"][key][1])
        self.assertTrue(check.matching(hypothetical, self.ref))
        with self.assertRaises(ValueError):
            check.matching(dict(hypothetical, wire_bytes="0"), self.ref)

    def test_no_substitutions(self):
        lines = self.receipt.splitlines(keepends=True)
        for mutated in (lines[:-1], lines + [lines[1]], lines[:1] + lines[2:] + [lines[1]],
                        lines[:-1] + [lines[1]], [lines[0].replace("rows", "terms")] + lines[1:]):
            with self.assertRaises(ValueError):
                check.derive("".join(mutated))


if __name__ == "__main__":
    unittest.main()
