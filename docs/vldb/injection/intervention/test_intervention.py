"""Tamper with control closures, replay markers, work intervals and resource ledgers."""
from copy import deepcopy
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from . import ledger, meter, partial, policy, register, verify, wire
from ...cardinality.capture import canonical
from audit_pack import parse
from prepare import digest

GRAPH = dict(triples=5, subjects=3, predicates=1, objects=2, shared=1)
RECORD = dict(roster=["case"], syntax={"case": ["ready"]})
CALL = dict(phase="primary", key="case")
STATE = "a" * 64
BODY = ("H 5 3 1 2 1 BASE 15 7 10 4 " + register.empty() + "\n"
        "V 0 primary 0 count 3 1 3 0 0 0 1 0 1 1 10 3 " + STATE + "\n"
        "E 1 10 7 14\n").encode()


def parse_base(data=BODY):
    return wire.decode(data, "BASE", GRAPH, RECORD, [CALL])[1]


class Decode(unittest.TestCase):
    def test_measured(self):
        self.assertEqual(parse_base()[0]["metrics"]["visits"], 3)
        for old, new in ((b"BASE", b"REPLAY"), (b" 0 count", b" 1 count"), (b"count 3", b"timeout 3"),
                         (b"primary", b"repeat"), (b"V 0", b"V 1"), (b"count 3", b"count 03"),
                         (b"count 3", b"count -"), (b"count 3", b"window -"),
                         (b"0 1 1 10", b"0 1 0 10"), (b" 14\n", b" 12\n"),
                         (b" 7 14", b" 6 14"), (b" 1 10 7", b" 2 10 7"), (b"aaa", b"lll")):
            with self.assertRaises(ValueError):
                parse_base(BODY.replace(old, new))

    def test_recorded_stop(self):
        original = parse_base(BODY.replace(b"count 3", b"timeout -"))
        calls = policy.replay(original, [()])
        self.assertEqual(calls[0]["stop"], 1)
        candidate = BODY.replace(b"BASE", b"REPLAY").replace(b"count 3", b"recorded_timeout -")
        result = wire.decode(candidate, "REPLAY", GRAPH, RECORD, calls)[1]
        self.assertEqual(verify.evaluate(original, result, [()], {})["comparisons"], [])
        for item in (candidate.replace(b"recorded_", b""), candidate.replace(b"aaa", b"bbb"),
                     candidate.replace(b"recorded_timeout -", b"count 0")):
            with self.assertRaises(ValueError):
                wire.decode(item, "REPLAY", GRAPH, RECORD, calls)
        result[0]["checks"] = 2
        with self.assertRaises(ValueError):
            verify.evaluate(original, result, [()], {})

    def test_refuse_zero_and_failed_substitution(self):
        for data in (BODY.replace(b"count 3", b"count 0"), BODY.replace(b"count 3", b"timeout -")):
            with self.assertRaises(ValueError):
                policy.replay(parse_base(data), [(3,)])

    def test_payload(self):
        raw = wire.packet("REPLAY", b"s\n", ["case"], policy.replay(parse_base(), [(3, None)]))
        self.assertEqual(raw, f"REPLAY 1 1\ns\nprimary 0 0 3,-1 {STATE}\n".encode())
        for queries in (b"s", b"s\n\n", b"s\r\n"):
            with self.assertRaises(ValueError):
                wire.packet("BASE", queries, ["case"], [CALL])

    def test_clock(self):
        example = dict(phase="primary", status="timeout", work_ns=4 * 10**9)
        verify.clock([example], "BASE", register.LIMITS)
        with self.assertRaises(ValueError):
            verify.clock([example | dict(work_ns=10)], "BASE", register.LIMITS)
        early = example | dict(status="window", work_ns=10)
        with self.assertRaises(ValueError):
            verify.clock([example, early], "BASE", register.LIMITS)
        verify.clock([example | dict(work_ns=1360 * 10**9), early], "BASE", register.LIMITS)
        with self.assertRaises(ValueError):
            verify.clock([example], "REPLAY", register.LIMITS)

    def test_metered_cost(self):
        self.assertEqual(verify.quantiles(range(1, 101)), dict(p50=50, p95=95, p99=99))
        self.assertEqual(verify.quantiles([]), {})
        summary = verify.charges(parse_base())
        self.assertEqual(summary["all"]["debit"], 5)
        self.assertEqual(summary["completed_ns"]["p99"], 10)

    def test_mutations(self):
        before = parse_base()
        after = deepcopy(before)
        after[0]["metrics"].update(searches=0, visits=0)
        claims = {"0": dict(lower=3, upper=4, kind="full")}
        hints = [(3,)]
        self.assertEqual(verify.evaluate(before, after, hints, claims)["totals"]["observed"], 4)
        for change in (dict(rows=0), dict(state="b"*64), dict(key="other"), dict(status="timeout"),
                       dict(checks=2), dict(metrics=after[0]["metrics"] | dict(hits=1))):
            with self.assertRaises(ValueError):
                verify.evaluate(before, [after[0] | change], hints, claims)
        for edits in (dict(upper=3), dict(lower=5)):
            with self.assertRaises(ValueError):
                verify.evaluate(before, after, hints, {"0": claims["0"] | edits})

    def test_partial(self):
        class Trial:
            registration = RECORD
            graph = GRAPH

        clean, rows = partial.prefix(BODY, "BASE", Trial, [CALL])
        self.assertEqual((clean["stop"], len(rows)), ("closed", 1))
        clipped, rows = partial.prefix(BODY[:-2], "BASE", Trial, [CALL, CALL])
        self.assertEqual((clipped["retained"], clipped["missing"]), (1, 1))
        self.assertEqual(dict(clipped["missing_by_phase"]), {"primary": 1})
        self.assertGreater(clipped["unfinished_bytes"], 0)
        bad, rows = partial.prefix(BODY.replace(b"count 3", b"timeout 3"), "BASE", Trial, [CALL])
        self.assertEqual((bad["stop"], bad["missing"], len(rows)), ("ValueError", 1, 0))


class Accounting(unittest.TestCase):
    def test_terminal_event(self):
        self.assertIn("live_threshold", ledger.labels("deferred"))
        self.assertNotIn("LIVE_BASE_start", ledger.labels("deferred"))
        self.assertIn("LIVE_HINT_exit", ledger.labels("followup"))
        self.assertNotIn("REPLAY_start", ledger.labels("followup"))
        self.assertEqual(ledger.labels("complete").count("proposal"), 1)

    @unittest.skipUnless(hasattr(os, "wait4"), "requires a POSIX observer")
    @patch.object(meter, "disk", return_value=30 << 20)
    def test_process_usage(self, _disk):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "observation"
            watcher = meter.Meter(path, time.time_ns() + 30 * 10**9)
            data = b"verified\n"
            cmd = [sys.executable, "-c", "import sys; sys.stdout.write(sys.stdin.read())"]
            self.assertEqual(watcher.execute("toy", cmd, data, 10), data)
            events = [parse(line) for line in (path / "events.jsonl").read_bytes().splitlines()]
            self.assertEqual([r["label"] for r in events], ["created", "toy_start", "toy_exit"])
            self.assertEqual(events[-1]["output"], digest(data))
            self.assertEqual(events[-1]["reason"], "exit")
            self.assertGreater(events[-1]["max_rss_bytes"], 0)
            self.assertEqual(events[-1]["elapsed_ns"], sum(e["stage_ns"] for e in events))
            self.assertEqual(events[-1], parse(canonical(watcher.timings[-1])))
