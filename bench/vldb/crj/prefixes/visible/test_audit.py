"""Synthetic collection boundary tests. No downloaded graph, query or tape."""

from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from ....wdbench.prepare import digest
from ...oracle.graph import Graph
from ...oracle.replay import simulate
from .. import prices, subset
from ..measure import demand_identity
from ..refine import Budget
from . import __main__ as cli, audit


class AggregateChecks(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = Path(folder.name) / "private"
        self.inputs = {"paired": (path.parent, path)}
        key = "private-query-placeholder"
        tape = simulate(Graph([1, 2], []), [(1, 2)], True, False, "paired")
        raw = json.dumps(tape).encode() + b"\n"
        path.write_bytes(raw)
        entry = dict(id=key, pairs=1, rows=1, sources=1, targets=1, demand_sha256=demand_identity(tape),
                     trace_sha256=digest(raw), memo=prices.recount(tape["events"]),
                     prices={name: prices.score(2 * (a+b), a+b) for name, (a, b) in prices.PRICES.items()})
        self.request = dict(id=key, events=2, opt=1, evidence="identical_transcript",
                            stages=dict(typed_rows=0), **{k: entry[k] for k in prices.SHAPE})
        item = dict(sha256=digest(raw), records=1, bytes=len(raw), offset=0)
        self.stub(prices, "catalog", {("paired", key): entry})
        self.stub(subset, "certified", {key: dict(bound=dict(initial=[1, 1]))})
        self.stub(subset, "load", ({}, [dict(case=key, crj_tape=item)]))
        self.stub(subset, "audit", dict(panel="crj", strategy="paired", private_bytes_checked=True,
                                       requests=[self.request]))

    def stub(self, target, name, result):
        replacement = patch.object(target, name, return_value=result)
        replacement.start()
        self.addCleanup(replacement.stop)

    def test_typed_empty_and_private_redaction(self):
        report = audit.audit(self.inputs)
        arm = report["arms"]["paired"]
        self.assertEqual((arm["typed_answers"], arm["typed_rows"]), (1, 0))
        self.assertEqual(arm["visible"]["prices"]["cells"]["fixed"], 1)
        self.assertEqual(arm["historical"]["full_panel"]["requests"], 1)
        for value in ("private-query-placeholder", self.request["trace_sha256"], self.request["demand_sha256"]):
            self.assertNotIn(value, json.dumps(report))

    def test_digest_only_and_censored_are_separate(self):
        self.stub(audit, "Budget", Budget(events=1))
        self.request["stages"]["typed_rows"] = None
        arm = audit.audit(self.inputs)["arms"]["paired"]
        self.assertEqual(arm["dispositions"], {"digest_only": 1})
        self.assertIsNone(arm["visible"])
        self.assertEqual(arm["historical"]["matched"]["requests"], 1)
        self.assertEqual(arm["historical"]["typed_matches"]["requests"], 0)
        self.assertIsNone(arm["historical"]["full_panel"])

    def test_matching_answer_cannot_price_an_omission(self):
        self.request["evidence"] = "omitted"
        arm = audit.audit(self.inputs)["arms"]["paired"]
        self.assertEqual(arm["typed_answers"], 1)
        self.assertIsNone(arm["visible"])
        self.assertEqual(arm["historical"]["matched"]["requests"], 0)
        self.assertIsNone(arm["historical"]["full_panel"])

    def test_changed_record_is_rejected(self):
        self.inputs["paired"][1].write_bytes(b"changed\n")
        with self.assertRaisesRegex(ValueError, "changed private record"):
            audit.audit(self.inputs)

    def test_failure_does_not_echo_input(self):
        out, err = StringIO(), StringIO()
        args = ["visible", "--paired", "private-folder", "private-tape"]
        with patch("sys.argv", args), patch.object(cli, "audit", side_effect=ValueError("private-record")):
            with redirect_stdout(out), redirect_stderr(err), self.assertRaises(SystemExit) as exc:
                cli.main()
        self.assertNotEqual(exc.exception.code, 0)
        self.assertEqual(out.getvalue(), "")
        self.assertNotIn("private-", err.getvalue())
