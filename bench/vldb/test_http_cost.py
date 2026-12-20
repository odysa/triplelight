"""Run with python3 bench/vldb/test_http_cost.py. No Rust build or dataset needed."""
import hashlib
import http.client
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import cold_http
import http_cost


NAME = "lubm_q9_triangle_wcoj"
BODY = b'{"head":{"vars":["x"]},"results":{"bindings":[{"x":{"type":"uri","value":"urn:a"}}]}}'
# Exercise real loopback connections, child termination and wait4. A change
# in whitespace is enough to fail the wire check despite equal typed answers.
SERVER = """
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
import os
import sys

binary, command, store, port, *flags = sys.argv
assert command == "serve" and flags == ["--disk", "--cache-mb=6144", "--no-stats"]
with (Path(store).parent / "starts").open("a") as out:
    print(Path(binary).name, os.getpid(), file=out)

class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        self.rfile.read(int(self.headers["Content-Length"]))
        self.server.count += 1
        body = BODY + (b" " if self.server.count == change else b"")
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body[:-1] if truncate else body)

server = HTTPServer(("127.0.0.1", int(port)), Handler)
server.count = 0
server.serve_forever()
"""


class HttpCost(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        (self.root / "lubm").mkdir()
        (self.root / "lubm/MANIFEST").write_text("fixture")
        self.output = self.root / "out.json"
        self.args = [str(self.root / f) for f in ["A", "B", "{suite}", "out.json"]] + ["--runs", "3", "--only", NAME]
        for tag in "AB":
            self.binary(tag)
        self.answer = http_cost.canonical(BODY, False)

    def binary(self, tag, change=0, body=BODY, truncate=False):
        path = self.root / tag
        config = f"BODY = {body!r}\nchange = {change}\ntruncate = {truncate}\n"
        path.write_text(f"#!{sys.executable}\n" + config + SERVER)
        path.chmod(0o700)

    def starts(self):
        starts = []
        for line in (self.root / "starts").read_text().splitlines():
            tag, pid = line.split()
            starts.append(tag)
            with self.assertRaises(ChildProcessError):
                http_cost.os.waitpid(int(pid), http_cost.os.WNOHANG)
        return "".join(starts)

    def test_fresh_starts_with_complete_samples(self):
        with patch.dict(http_cost.ANSWERS, {NAME: self.answer}):
            http_cost.main(self.args)
        self.assertEqual(self.starts(), "ABBA")
        row = json.loads(self.output.read_text())["queries"][NAME]
        self.assertEqual(row["answer"], self.answer)
        self.assertEqual(row["wire_sha256"], hashlib.sha256(BODY).hexdigest())
        for tag in "AB":
            self.assertEqual(len(row[tag]), 2)
            for sample in row[tag]:
                self.assertEqual(len(sample["warmup_ms"]), 2)
                self.assertEqual(len(sample["timed_ms"]), 3)
                self.assertEqual(sample["responses_checked"], 5)
                self.assertEqual(sample["bytes"], len(BODY))
                self.assertGreater(sample["server_peak_kib"], 0)
                cpu = sample["server_user_ms"] + sample["server_system_ms"]
                self.assertEqual(sample["server_cpu_ms_per_request"], cpu / 5)

    def test_middle_response_change_fails_and_reaps_server(self):
        self.binary("B", change=4)
        with patch.dict(http_cost.ANSWERS, {NAME: self.answer}):
            with self.assertRaisesRegex(RuntimeError, "wire mismatch.*request 4"):
                http_cost.main(self.args)
        self.assertEqual(self.starts(), "AB")
        self.assertFalse(self.output.exists())

    def test_different_but_stable_candidate_is_rejected(self):
        self.binary("B", body=BODY + b" ")
        with self.assertRaisesRegex(RuntimeError, "wire mismatch.*request 1"):
            http_cost.main(self.args)
        self.assertEqual(self.starts(), "AB")
        self.assertFalse(self.output.exists())

    def test_truncated_body_is_not_a_sample(self):
        self.binary("A", truncate=True)
        with self.assertRaises(http.client.IncompleteRead):
            http_cost.main(self.args)
        self.assertEqual(self.starts(), "A")
        self.assertFalse(self.output.exists())

    def test_consistently_wrong_typed_answer_fails(self):
        with self.assertRaisesRegex(RuntimeError, "typed answer mismatch"):
            http_cost.main(self.args)
        self.assertEqual(self.starts(), "ABBA")
        self.assertFalse(self.output.exists())

    def cold_args(self, blocks=1):
        return [*self.args[:2], str(self.output), "--lubm", str(self.root / "lubm"), "--blocks", str(blocks), "--warm", "3"]

    def test_cold_and_warm_starts_have_separate_cpu_and_wall_scopes(self):
        with patch.dict(cold_http.ANSWERS, {"q14": self.answer}):
            cold_http.main(self.cold_args(blocks=2))
        self.assertEqual(self.starts(), "A" + "ABBA" * 4)
        row = json.loads(self.output.read_text())["queries"]["q14"]
        self.assertEqual(row["answer"], self.answer)
        self.assertEqual(row["wire_sha256"], hashlib.sha256(BODY).hexdigest())
        for phase, count in [("cold", 1), ("warm", 4)]:
            for tag in "AB":
                self.assertEqual(len(row[phase][tag]), 4)
                for sample in row[phase][tag]:
                    cpu = sample["server_user_ms"] + sample["server_system_ms"]
                    self.assertEqual(sample["server_cpu_ms_per_request"], cpu / count)
                    self.assertEqual(sample["responses_checked"], count)
                    self.assertGreater(sample["first_ms"], 0)
                    self.assertEqual(len(sample.get("warm_ms", [])), count - 1)
                    if phase == "warm":
                        self.assertEqual(sorted(sample["warm_ms"])[1], sample["warm_median_ms"])

    def test_cold_driver_rejects_incorrect_prime(self):
        with self.assertRaisesRegex(RuntimeError, "typed answer mismatch"):
            cold_http.main(self.cold_args())
        self.assertEqual(self.starts(), "A")
        self.assertFalse(self.output.exists())

    def test_cold_driver_rejects_last_warm_response_change(self):
        self.binary("B", change=4)
        with patch.dict(cold_http.ANSWERS, {"q14": self.answer}):
            with self.assertRaisesRegex(RuntimeError, "wire mismatch.*request 4"):
                cold_http.main(self.cold_args())
        self.assertEqual(self.starts(), "AABBAAB")
        self.assertFalse(self.output.exists())

    def test_peak_excludes_pre_exec_memory_on_linux(self):
        usage = SimpleNamespace(ru_utime=1, ru_stime=1, ru_maxrss=123456)
        with patch.object(sys, "platform", "linux"):
            with patch.object(Path, "read_text", return_value="VmPeak: 99999 kB\nVmHWM:    4096 kB\n"):
                sample = http_cost.server_usage(usage, 2, http_cost.linux_peak(111))
            self.assertEqual(sample["peak_source"], "VmHWM")
            self.assertEqual(sample["server_peak_kib"], 4096)
            self.assertEqual(sample["wait4_peak_kib"], 123456)
            with patch.object(Path, "read_text", return_value=""):
                with self.assertRaises(RuntimeError):
                    http_cost.linux_peak(111)

    def test_units(self):
        usage = SimpleNamespace(ru_utime=1.5, ru_stime=0.5, ru_maxrss=4096)
        for system, peak in [("linux", 4096), ("darwin", 4)]:
            with patch.object(sys, "platform", system):
                sample = http_cost.server_usage(usage, 4)
                self.assertEqual(sample["server_peak_kib"], peak)
                self.assertEqual(sample["server_cpu_ms_per_request"], 500)


if __name__ == "__main__":
    unittest.main()
