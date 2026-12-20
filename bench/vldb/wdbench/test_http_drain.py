"""Exercise the independent cap boundary, the bounded tail and recovery of the next request."""
import contextlib
import http.client
import io
import json
import os
import subprocess
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import audit_pack
import http_drain
import prepare
import run
import worker
from test_protocol import Fixture, body, iri

CHUNKED = b"Transfer-Encoding: chunked\r\n"
DATA = b"4\r\ndata\r\n"
END = b"0\r\n\r\n"


def chunk(payload):
    return b"%x\r\n" % len(payload) + payload + b"\r\n"


class Drain(Fixture):
    def request(self, wire, *, header=CHUNKED, limit=4, status=200, timeout=2, enabled=True, stream=io.BytesIO,
                alive=True, before=None, after=None, killed=0):
        args = SimpleNamespace(http_drain=enabled, max_bytes=limit, timeout=timeout, grace=0, output=self.root)
        session = worker.Worker("http", None, args, self.root)
        session.starts = 1
        session.proc = Mock(stdout=None, stdin=None, returncode=-15)
        session.proc.poll.return_value = None if alive else -15
        session.port = 80
        if after is not None:
            session.ready = {"oom_kill": 0}
            session.leaf = Mock(controls={})
            session.leaf.snapshot.side_effect = [before or {"oom_kill": 0}, after]
            session.leaf.change.return_value = {}
            session.leaf.close.return_value = {"oom_kill": killed}
        raw = (f"HTTP/1.1 {status} status\r\n".encode() +
               b"Content-Type: application/sparql-results+json\r\n" + header + b"\r\n" + wire)
        response = http.client.HTTPResponse(SimpleNamespace(makefile=lambda _: stream(raw)))
        response.begin()
        with patch("worker.http.client.HTTPConnection") as factory:
            factory.return_value.getresponse.return_value = response
            result, payload = session.ask(b"request")
            factory.return_value.close.assert_called_once()
        self.assertTrue(response.isclosed())
        if "drain" in result:
            self.assertIsNone(payload)
            self.assertNotIn("typed", result)
            self.assertNotIn("http_ns", result)
            record = result["drain"]
            self.assertEqual(record["cap_wall_ns"] + record["discard_ns"], result["wall_ns"])
            self.assertEqual(record["reason"] == "complete", session.proc is not None)
            self.assertEqual(result["aborted"], session.proc is None)
            self.assertIn(result["status"], {"oversized_bytes", "worker_oom"})
        return result, payload

    def test_ordinary_cap_and_exact_length(self):
        for header, data in ((CHUNKED, DATA + END), (b"Content-Length: 4\r\n", b"data")):
            for enabled in (False, True):
                sample, answer = self.request(data, header=header, enabled=enabled)
                self.assertEqual((sample["status"], answer), ("ok", b"data"))
                self.assertNotIn("drain", sample)
            original, _ = self.request(data, header=header, limit=3, enabled=False)
            self.assertEqual(original["status"], "oversized_bytes")
            self.assertTrue(original["aborted"])
            self.assertNotIn("drain", original)
            recovered, _ = self.request(data, header=header, limit=3)
            self.assertEqual(recovered["drain"]["reason"], "complete")
            self.assertEqual(recovered["drain"]["payload_bytes"], 4)
        result, _ = self.request(DATA + chunk(b"!") + END)
        self.assertEqual(result["drain"]["payload_bytes"], 1)

    def test_fixed_recovery_budget_and_bounded_reads(self):
        class Sized(io.BytesIO):
            def read(self, size=-1):
                if not 0 < size <= 256 << 10:
                    raise AssertionError(size)
                return super().read(size)
        with patch.object(http_drain, "LIMIT", 300000):
            response = DATA + chunk(b"x" * 300000)
            valid, _ = self.request(response + END, stream=Sized)
            self.assertEqual(valid["drain"]["payload_bytes"], 300000)
            refused, _ = self.request(response + chunk(b"!") + END, stream=Sized)
            self.assertEqual(refused["drain"]["reason"], "byte_limit")
            self.assertEqual(refused["drain"]["payload_bytes"], 300000)
        huge, _ = self.request(b"", header=b"Content-Length: 9999999999\r\n")
        self.assertEqual(huge["drain"]["reason"], "byte_limit")
        self.assertEqual(huge["drain"]["payload_bytes"], 0)

    def test_truncated_and_ambiguous_frames(self):
        for tail in (b"", b"x", b"x\r\n", b"x\r\n0\r\n", b"x\r\n0\r\nX: y\r\n\r\n",
                     b"x--0\r\n\r\n", b"x\r\nz\r\n"):
            sample, _ = self.request(DATA + b"1\r\n" + tail)
            self.assertEqual(sample["drain"]["reason"], "framing_or_transfer")
        truncated, _ = self.request(b"", header=b"Content-Length: 5\r\n")
        self.assertEqual(truncated["drain"]["reason"], "framing_or_transfer")
        for header, wire in ((CHUNKED + b"Content-Length: 5\r\n", DATA + END), (CHUNKED, b"4\r\nda")):
            sample, _ = self.request(wire, header=header)
            self.assertEqual(sample["status"], "transport_error")
            self.assertNotIn("drain", sample)
        denied, _ = self.request(CHUNKED, status=503, header=b"Content-Length: 25\r\n")
        self.assertEqual(denied["status"], "oversized_bytes")
        self.assertNotIn("drain", denied)

    def test_existing_deadline_can_only_shrink(self):
        class Blocked(io.BytesIO):
            def read(self, size=-1):
                threading.Event().wait(2)
                return super().read(size)
        for original, extra in ((2, .02), (.02, 2)):
            start = time.monotonic()
            with patch.object(http_drain, "TIMEOUT_NS", int(extra * 1e9)):
                sample, _ = self.request(chunk(b"excess") + END, stream=Blocked, timeout=original)
            self.assertEqual(sample["drain"]["reason"], "deadline")
            self.assertLess(time.monotonic() - start, 1)
        early, _ = self.request(DATA + END, timeout=.02, stream=Blocked)
        self.assertEqual(early["status"], "client_timeout")
        self.assertNotIn("drain", early)

    def test_worker_exit_pressure_and_late_oom(self):
        data = DATA + chunk(b"tail") + END
        stale, _ = self.request(data, alive=False)
        self.assertEqual(stale["drain"]["reason"], "worker_exit")
        pressure, _ = self.request(data, after={"oom_kill": 0, "oom": 1})
        self.assertEqual(pressure["drain"]["reason"], "memory_pressure")
        killed, _ = self.request(data, after={"oom_kill": 1}, killed=1)
        self.assertEqual(killed["status"], "worker_oom")
        self.assertEqual(killed["drain"]["reason"], "worker_oom")
        late, _ = self.request(data[:-1], after={"oom_kill": 0}, killed=1)
        self.assertEqual(late["drain"]["reason"], "worker_oom")

    def test_separate_receipt_protocol(self):
        with contextlib.redirect_stderr(io.StringIO()):
            for options in (["--ids", "x"], ["--http", "x", "--ids", "y"], ["--http", "x"]):
                with self.assertRaises(SystemExit):
                    run.main(["source", "store", "out", "--http-drain", *options])
        for meta, samples in (({"http_drain": http_drain.policy()}, []), ({}, [{"drain": {}}])):
            with self.assertRaisesRegex(ValueError, "experimental drain"):
                audit_pack.candidate(meta, samples, [], [], {}, None)


@unittest.skipUnless(os.getenv("WDBENCH_HTTP"), "provide a compiled TripleLight server")
class Server(Fixture):
    def test_capped_scan_then_sentinel_on_same_process(self):
        binary = os.environ["WDBENCH_HTTP"]
        data = self.root / "input.nt"
        store = self.root / "store"
        data.write_text("".join(f"<urn:s{i}> <urn:p> <urn:o{i}> .\n" for i in range(4096)))
        subprocess.run([binary, "build-disk", data, store, "--build-external"], check=True, timeout=60,
                       capture_output=True)
        patterns = [b"?x1 <urn:p> ?x2 ."] * 2
        second = max(range(2), key=lambda i: prepare.Case("fixture", i+1, b"").rank)
        patterns[second] = b"<urn:s0> <urn:p> ?x2 ."
        self.patterns(*patterns)
        expected = run.canonical(body(["x2"], [{"x2": iri("o0")}]), False)
        for label, flags in (("standard", []), ("drain", ["--http-drain"])):
            out = self.root / label
            args = [str(self.root), str(store), str(out), "--http", binary, "--fixture-triples", "4096",
                    "--cache-mb", "16", "--max-bytes", "512", *flags]
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(run.main(args), 0)
            capped, next_row = map(json.loads, (out / "samples.jsonl").read_text().splitlines())
            meta = json.loads((out / "receipt.json").read_bytes())
            self.assertEqual(capped["status"], "oversized_bytes")
            self.assertEqual(next_row["typed"], expected)
            self.assertEqual(next_row["start"], 1 if flags else 2)
            if flags:
                self.assertEqual(meta["http_drain"], http_drain.policy())
                self.assertEqual(capped["drain"]["reason"], "complete")
            else:
                self.assertNotIn("http_drain", meta)
                self.assertNotIn("drain", capped)


if __name__ == "__main__":
    unittest.main()
