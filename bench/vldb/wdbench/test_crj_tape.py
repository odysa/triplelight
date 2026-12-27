"""Diagnostic-only capture, using a synthetic worker with no store."""
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from types import SimpleNamespace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from audit_pack import ordered
from dispatch import COUNTERS
import paired_subset as runner
import paired_trace
from prepare import digest
from worker import Worker, worker_env


class Tape(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        binary = root / "MANIFEST"
        binary.write_bytes(b"fake")
        self.output = root / "test"
        self.command = [str(root), str(root), str(self.output), "--case-list", "crj",
                        "--ids", str(binary), "--crj", "paired", "--crj-tape"]

    def test_only_single_diagnostic_ids_policy(self):
        for switch in (["--timing"], ["--http", "other"], ["--crj", "independent"]):
            with redirect_stderr(StringIO()), self.assertRaises(SystemExit):
                runner.main(self.command + switch)
        self.assertFalse(self.output.exists())

    def test_reject_unknown_or_inconsistent_expansion_status(self):
        base = dict(scheduler_ns=0, probe_ns=0, predicate_known=True, trace_omitted=False)
        for fields in (dict(trace_status="complete"), dict(trace_profile="expanded-v1"),
                       dict(trace_profile="expanded-v1", trace_status="write_error"),
                       dict(trace_profile="expanded-v1", trace_status="unknown")):
            with self.assertRaises(ValueError):
                runner.tape_fields(dict(base, **fields))

    def test_each_completed_record_requires_an_unambiguous_dispatch(self):
        args = SimpleNamespace(trace_path=self.output.with_suffix(".tape"),
                               dispatch_path=self.output.with_suffix(".log"), crj="paired")
        data = dict(dict.fromkeys(COUNTERS, 0), v=1, strategy="paired", reason="eligible",
                    eligible=True, fallback=False, plus=True, inverse=False, predicate_known=True,
                    trace_omitted=False, probe_ns=0)

        def line(**changes):
            return json.dumps(data | changes).encode() + b"\n"

        def receipt():
            return runner.tape_receipt(args, 0, 0)

        for public, count, valid in [(line(), 1, True), (line(trace_omitted=True), 0, True),
                                     (line(), 0, False), (b"", 1, False), (line(), 2, False),
                                     (line(trace_omitted=True), 1, False)]:
            args.dispatch_path.write_bytes(public)
            args.trace_path.write_bytes(b"{}\n" * count)
            self.assertEqual("error" not in receipt(), valid)

        for public in (b'{"fallback":true,' + line()[1:], line(v=True), line(fallback=True)):
            args.dispatch_path.write_bytes(public)
            with self.assertRaises(ValueError):
                receipt()
        with self.assertRaises(ValueError):
            paired_trace.project(b"TL_CRJ_TRACE rollback failed: synthetic\n", b"", "baseline", "paired")

    def test_offsets_omission_restart_and_partial_write(self):
        panel = Path(runner.__file__).with_name("paired_cases") / "crj.json"
        selected = [c for c in ordered("full") if c.key in json.loads(panel.read_bytes())["query_sha256"]]
        token = b'{"private_fixture":42}\n'

        def start(worker, *, stderr=None):
            worker.starts += 1

        def ask(worker, query):
            i = worker.assigned = getattr(worker, "assigned", 0) + 1
            if i in (1, 5):
                worker.start()
            env = worker_env(worker.args)
            with Path(env["TL_CRJ_TRACE"]).open("ab") as f:
                if i != 2:
                    f.write(token if i != 10 else token[:-1])
            event = dict(dict.fromkeys(COUNTERS, 0), v=1, strategy="paired", reason="eligible",
                         eligible=True, fallback=False, plus=True, inverse=False, predicate_known=True,
                         trace_omitted=i == 2, scheduler_ns=i, probe_ns=100+i)
            if i in (2, 3, 10):
                status = {2: "pair_limit", 3: "complete", 10: "write_error"}[i]
                event.update(trace_profile="expanded-v1", trace_status=status, trace_omitted=i != 3)
            with Path(env["TL_CRJ_LOG"]).open("a") as f:
                print(json.dumps(event), file=f)
            return dict(start=worker.starts, status="memory_limit", ids_ns=1, wall_ns=2), None

        with patch.object(runner, "select", return_value=("crj", selected)), \
                patch.object(Worker, "start", start), patch.object(Worker, "ask", ask), redirect_stdout(StringIO()):
            self.assertEqual(runner.main(self.command), 2)
        trace = self.output.with_name("test.private") / "events.trace"
        self.assertEqual(trace.stat().st_mode & 0o077, 0)
        self.assertEqual(trace.parent.stat().st_mode & 0o077, 0)
        self.assertEqual(trace.read_bytes(), token * 8 + token[:-1])
        samples = (self.output / "samples.jsonl").read_bytes()
        self.assertNotIn(b"private_fixture", samples)
        rows = [json.loads(line) for line in samples.splitlines()]
        self.assertTrue(all(not {"wall_ns", "ids_ns"}.intersection(r) for r in rows))
        self.assertEqual(rows[-1]["trace"]["error"], "malformed_crj_tape")
        self.assertEqual(rows[-1]["crj_tape"]["batches"][0]["trace_status"], "write_error")
        summary = json.loads((self.output / "summary.json").read_bytes())
        self.assertEqual(summary["modes"]["ids"]["all"]["crj_tape_statuses"],
                         {"complete": 1, "pair_limit": 1, "write_error": 1})
        offset = 0
        for i, row in enumerate(rows[:-1], 1):
            tape = row["crj_tape"]
            raw = b"" if i == 2 else token
            self.assertEqual((tape["offset"], tape["records"], tape["bytes"], tape["sha256"]),
                             (offset, int(i != 2), len(raw), digest(raw)))
            clocks = dict(scheduler_ns=i, probe_ns=100+i, trace_omitted=i == 2, predicate_known=True)
            if i in (2, 3):
                clocks.update(trace_profile="expanded-v1", trace_status="complete" if i == 3 else "pair_limit")
            self.assertEqual(tape["batches"], [clocks])
            offset += len(raw)
