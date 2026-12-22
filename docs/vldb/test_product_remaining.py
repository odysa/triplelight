"""A control pairing can only gain a check from an independent, complete integer."""

from types import SimpleNamespace
import unittest

from . import product_remaining as r, product_review
from factor_diagnostic import encoded
from factor_scope import digest


class Pending(unittest.TestCase):
    def test_zero_wide_overlap_disagreement_and_absence(self):
        left = {"a": 0, "b": 1 << 84, "c": 5, "d": 7}
        right = {"b": 1 << 84, "c": 4, "e": 1}
        values, tiers, conflicts = r.reconcile("abcdf", dict(first=left, next=right))
        self.assertEqual(values, {"a": 0, "b": 1 << 84, "d": 7})
        self.assertEqual(tiers, {"first": 2, "first+next": 1, "conflict": 1, "unresolved": 1})
        self.assertEqual(conflicts, 1)
        for value in (-1, False, "1", None, 1.5):
            with self.assertRaises(ValueError):
                r.reconcile("a", dict(first={"a": value}))
        with self.assertRaises(ValueError):
            r.reconcile("aa", dict(first=left))

    def test_equal_pair_is_insufficient(self):
        entry = SimpleNamespace(key="a", query=b"p")
        modes = r.guarded_capture.MODES
        records = {(entry.query, m): dict(status="ok", shutdown="complete", route=m, number=6) for m in modes}
        pin = dict(receipts=digest(encoded(list(records.values()))))
        r.validate(records, [entry], pin)
        for evidence, verdict in (({}, "unverified"), ({"a": 7}, "mismatch"), ({"a": 6}, "match")):
            panel = product_review.paired([entry], records, modes, evidence)
            self.assertEqual(panel["paired_scalars"], {"same": 1})
            self.assertEqual(panel["outcomes"], {m: {verdict: 1} for m in modes})
        records[entry.query, "guarded"]["number"] = 7
        with self.assertRaises(ValueError):
            r.validate(records, [entry], pin)

    def test_preserve_first_publication(self):
        self.assertEqual(digest((r.OUT / "checks.json").read_bytes()), r.EARLIER)
        request = r.read(r.OUT / "remaining.json")
        self.assertEqual((request["assigned"], request["attempts"], request["previous_confirmed"]), (333, 6, 330))
        self.assertEqual(request["earlier"], r.EARLIER)
