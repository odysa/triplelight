"""Synthetic budget wire, proof and startup checks. No worker or graph is required."""
from contextlib import redirect_stderr
from io import BytesIO, StringIO
import json
from tempfile import TemporaryFile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import paired_guards
import paired_subset
import paired_trace
import worker

PAID = "paid-pivots"
METER = (b"plan_trace strategy=anchored-chain patterns=0 in=1 out=2 us=4 mode=paid-pivots outcome=Complete "
         b"work=37 seeks=3 probes=5 seeds=2 arrivals=7 transfers=1 staged_rows=2\n")
WIDTH = b"plan_trace strategy=anchored-chain patterns=2 in=1 out=9 us=4 width=64 | private text\n"


def sample(raw, request=PAID, verify=True):
    opts = SimpleNamespace(chain=PAID, memory_chain=request, verify_chain_budget=verify,
                           anchor="frontier", crj=None, crj_tape=False)
    with TemporaryFile() as plan, TemporaryFile() as crj:
        def ask(_):
            plan.write(raw)
            plan.flush()
            return {"status": "memory_limit"}, None

        session = SimpleNamespace(mode="ids", ask=ask)
        case = SimpleNamespace(key="fixture", query=b"")
        row = paired_subset.sample(session, paired_trace.Capture(plan, crj), opts, case, {})
        return row["trace"]


class BudgetTrace(unittest.TestCase):
    def test_explicit_control_and_old_wire_are_distinct(self):
        legacy = sample(METER, None, False)
        self.assertIsNone(legacy["error"])
        self.assertEqual(legacy, sample(METER))
        self.assertEqual(legacy, sample(METER, verify=False))
        self.assertEqual(sample(METER, None)["error"], "policy_conflict")
        self.assertEqual(sample(METER.replace(b"paid-pivots", b"replay"))["error"], "policy_conflict")
        for raw in (b"", WIDTH):
            for request in (None, PAID):
                trace = sample(raw, request)
                self.assertIsNone(trace["error"])
                self.assertEqual(trace["physical"], [])
                self.assertNotIn("private", json.dumps(trace))

    def test_invalid_raw_proof_is_not_projected(self):
        for malformed in (
            METER * 2, METER[:-1], METER.replace(b"in=1", b"in=0"), METER.replace(b"patterns=0 ", b""),
            METER.replace(b"patterns=0", b"patterns=77"), METER.replace(b"us=4", b"us=x"),
            METER.replace(b"us=4", b"us=4 unknown=private"), METER.replace(b"work=37", b"work=20"),
            METER.replace(b"work=37", b"work=67108865"), METER.replace(b"mode=paid-pivots", b"width=64"),
            METER.replace(b"anchored-chain", b"ground"), WIDTH.replace(b"width=64", b"width=64 work=37"),
            METER.replace(b"out=2", b"out=0").replace(b"Complete", b"WorkLimit"),
            METER.replace(b"out=2", b"out=0").replace(b"Complete", b"RowLimit"),
        ):
            with self.subTest(raw=malformed):
                self.assertEqual(sample(malformed), {"error": "malformed_trace"})
                self.assertEqual(sample(malformed, verify=False), {"error": "malformed_trace"})

    def test_full_budget_and_partial_staging_are_distinct(self):
        full = METER.replace(b"work=37", b"work=67108864")
        self.assertIsNone(sample(full)["error"])
        refusal = full.replace(b"out=2", b"out=0").replace(b"Complete", b"WorkLimit")
        row = refusal.replace(b"WorkLimit", b"RowLimit").replace(b"67108864", b"67108863")
        row = row.replace(b"staged_rows=2", b"staged_rows=100000")
        for raw in (refusal, row, METER.replace(b"Complete", b"Workspace").replace(b"out=2", b"out=0")):
            trace = sample(raw + WIDTH)
            self.assertIsNone(trace["error"])
            event, = trace["physical"]
            self.assertEqual(event["counters"]["out"], 0)
            self.assertGreater(event["counters"]["staged_rows"], 0)
        self.assertEqual(sample(row.replace(b"100000", b"100001")), {"error": "malformed_trace"})

    def test_verifier_needs_a_wire_request(self):
        argv = [".", ".", "out", "--case-list", "reference-limits", "--trace-plan",
                "--reference", "ref", "--isolated-bnodes", "--verify-chain-budget"]
        with patch.object(paired_subset, "execute") as run, redirect_stderr(StringIO()):
            with self.assertRaises(SystemExit):
                paired_guards.main(argv)
            run.assert_not_called()
            paired_guards.main([*argv, "--chain", PAID])
            args = run.call_args.args[1]
            self.assertTrue(args.verify_chain_budget)
            self.assertIsNone(args.memory_chain)


class Readiness(unittest.TestCase):
    def test_exact_frame(self):
        args = SimpleNamespace(expected_triples=17, timeout=1, grace=0, startup_timeout=1)
        session = worker.Worker("ids", None, args, None)
        session.proc = SimpleNamespace(poll=lambda: None, stdout=BytesIO(b"ready 17\n"))
        session.await_ready()
        for raw in (b"ready 17", b"ready 17".ljust(128) + b"late\n", b"ready 017\n", b"ready 18\n"):
            session.proc.stdout = BytesIO(raw)
            with self.assertRaises(RuntimeError):
                session.await_ready()

    def test_one_exact_count_only(self):
        cell = dict(type="literal", datatype="http://www.w3.org/2001/XMLSchema#integer", value="17")
        row = {"n": cell}

        def frame(*bindings):
            return json.dumps({"head": {"vars": ["n"]}, "results": {"bindings": bindings}}).encode()

        correct = frame(row)
        worker.check_count(correct, 17)
        for raw in (frame(), frame(row, row), frame({"n": dict(cell, type="uri")}),
                    frame({"n": dict(cell, value=17.9)}), frame({"n": dict(cell, value="private")}),
                    correct.replace(b'"value":', b'"value":"0","value":'), correct.replace(b'"n"', b'"x"'),
                    correct.replace(b'"17"', b'"18"'), b"private"):
            with self.assertRaises(RuntimeError) as error:
                worker.check_count(raw, 17)
            self.assertNotIn("private", str(error.exception))
