"""Inject missing, partial and duplicate records into a small offline ledger."""

import unittest

from packed_compare import PROTOCOL, checked_outcomes, unpack, validate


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

    def test_portable_records_reject_surplus_private_fields_and_segment_gaps(self):
        shapes = {"multiple_bgps/1": "single"}
        item = [["timeout", 1, {"tail.sparse": 1}, None]]
        public = dict(**PROTOCOL, samples_sha256="0" * 64, receipt_sha256="1" * 64,
                      binaries={"ids": "2" * 64}, arms=["off"], cohort="pairs",
                      filter_mode="off", shapes=shapes, attempts={"ids.off": item})
        validate(public)
        validate(dict(public, order="pair", filter_mode="hybrid", multi="adaptive", borrow=True))
        rows = unpack(item, shapes, False)
        self.assertEqual(checked_outcomes(rows, shapes), {"multiple_bgps/1": "timeout"})
        for change in ({"private": "extra"}, {"order": "bad"}, {"multi": "bad"}, {"borrow": 1}, {"arms": ["invalid"]}, {"samples_sha256": "bad"},
                       {"shapes": {"unrecognized": "single"}}, {"filter_mode": "other"}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                validate(dict(public, **change))
        with self.assertRaises(ValueError):
            unpack([["timeout", 2, {}, None]], shapes, False)
        with self.assertRaises(ValueError):
            checked_outcomes(unpack([["timeout", 1, {"private": 1}, None]], shapes, False), shapes)
        with self.assertRaises(ValueError):
            unpack([["timeout", 1, {}, 1]], shapes, True)
