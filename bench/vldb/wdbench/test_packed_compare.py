"""Inject missing, partial and duplicate records into a small offline ledger."""

import unittest

from packed_compare import checked_outcomes


class PackedComparison(unittest.TestCase):
    def test_typed_and_incomplete(self):
        expected = {"a": "single", "b": "multi"}
        ok = dict(case="a", shape="single", events={}, status="ok", id_rows=2, typed=[2, "0" * 64])
        timeout = dict(case="b", shape="multi", events={}, status="timeout")
        self.assertEqual(checked_outcomes([ok, timeout], expected), {"a": ok["typed"], "b": "timeout"})
        broken = [[ok], [ok, ok], [timeout, ok], [dict(ok, id_rows=1), timeout],
                  [dict(ok, typed=[1, "bad"]), timeout], [ok, dict(timeout, typed=ok["typed"])],
                  [ok, dict(timeout, status="unrecognized")], [dict(ok, shape="multi"), timeout]]
        for rows in broken:
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                checked_outcomes(rows, expected)
