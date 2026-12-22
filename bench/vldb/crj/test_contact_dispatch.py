"""Dispatch checks must reject a stale worker masquerading as a new treatment."""

import gzip
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import contact_dispatch as audit


class Witness(unittest.TestCase):
    def check(self, observed, *, timed=None, status="ok", weighted=None):
        with (
            tempfile.TemporaryDirectory() as scratch,
            patch.dict(audit.CAMPAIGNS, {"": "ledger times"}, clear=True),
        ):
            root = Path(scratch)
            meta = dict(source="source", tree="tree", binaries={"http": "h", "ids": "i"})
            row = dict(mode="ids", name="case", plan="contact-wide", sweep="row", status=status)
            tagged = dict(row, dispatch=observed, factors=["factor"])
            plain = [] if timed is None else [row | timed]
            for name, rows in [("ledger", [tagged]), ("times", plain)]:
                panel = dict(meta=meta, rows=rows)
                if name == "ledger" and weighted is not None:
                    panel["plans"] = {"contact-wide": weighted}
                (root / f"{name}.json.gz").write_bytes(gzip.compress(json.dumps(panel).encode()))
            reports, _ = audit.links(root)
            return reports["ledger.json.gz"]["counts"]

    def test_observed_policy_and_width_are_required(self):
        hit = dict(contact_policy="wide", thread_bits=16)
        self.assertEqual(self.check([hit], timed={}), {"confirmed": 1})
        for wrong in (
            [],
            [dict(contact_policy="thread")],
            [dict(contact_policy="wide")],
            [hit, hit],
        ):
            with self.subTest(wrong=wrong), self.assertRaises(ValueError):
                self.check(wrong)
        with self.assertRaises(ValueError):
            self.check([hit], weighted=[dict(contact_policy="thread")])

    def test_clock_requires_same_observed_worker_and_orientation(self):
        for wrong in (
            dict(mode="http"),
            dict(name="other"),
            dict(plan="contact-thread"),
            dict(sweep="column"),
        ):
            with self.subTest(wrong=wrong), self.assertRaises(ValueError):
                self.check([dict(contact_policy="wide", thread_bits=16)], timed=wrong)

    def test_timeout_retained_without_confirmation(self):
        self.assertEqual(self.check([], status="timeout"), {"unconfirmed_timeout": 1})
        with self.assertRaises(ValueError):
            self.check([], timed={}, status="timeout")
