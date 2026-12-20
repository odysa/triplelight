"""Exercise fairness_client.rs on loopback without a TripleLight build or store."""
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import os
from pathlib import Path
import subprocess
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from fairness import FORMS, concurrent, percentiles, slow


BODIES = {"q14": bytes(range(256)) * 400, "point": b"point", "join": b"join"}


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def handle(self):
        try:
            super().handle()
        except (BrokenPipeError, ConnectionResetError):
            # A mismatch on one client intentionally cancels the others.
            pass

    def log_message(self, *args):
        pass

    def do_POST(self):
        name = self.rfile.read(int(self.headers["Content-Length"])).decode()
        body = BODIES[name]
        self.send_response(200)
        if name == "q14":
            # Let the probe client overlap with this short fixture.
            time.sleep(.005)
            self.send_header("Transfer-Encoding", "chunked")
            self.end_headers()
            for block in (body[:3], body[3:]):
                self.wfile.write(f"{len(block):x}\r\n".encode() + block + b"\r\n")
            self.wfile.write(b"0\r\n\r\n")
        else:
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)


class Fairness(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        work = tempfile.TemporaryDirectory()
        cls.addClassCleanup(work.cleanup)
        cls.work = Path(work.name)
        source = Path(__file__).with_name("fairness_client.rs")
        subprocess.run(["rustc", "--edition=2024", "-Dwarnings", source, "-o", cls.work / "client"], check=True)
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.port = server.server_port
        cls.addClassCleanup(server.server_close)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        cls.addClassCleanup(server.shutdown)

    def setUp(self):
        for name, body in BODIES.items():
            (self.work / f"{name}.form").write_text(name)
            (self.work / f"{name}.json").write_bytes(body)

    def test_staggered_clients_and_uneven_rounds(self):
        for case, warm, timed in [("small", 6, 10), ("large", 3, 5), ("mixed", 51, 85), ("burst", 4, None)]:
            with self.subTest(case=case):
                result = concurrent(self.work, self.port, 3, case, 5)
                self.assertEqual(len(result["warmup"]), warm)
                if timed:
                    self.assertEqual(len(result["samples"]), timed)
                else:
                    self.assertEqual(result["queries"]["q14"]["count"], 5)
                    self.assertGreater(result["queries"]["point"]["count"], 0)
                self.assertEqual({s[0] for s in result["samples"]}, {0, 1, 2})
                for _, _, start, status, end in result["samples"]:
                    self.assertLessEqual(start, status)
                    self.assertLessEqual(status, end)

    def test_wire_mismatch_before_barrier_stops_all_clients(self):
        (self.work / "point.json").write_bytes(b"wrong")
        cmd = [self.work / "client", str(self.port), "3", "burst", "5"]
        result = subprocess.run(cmd, cwd=self.work, capture_output=True, timeout=10)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(b"answer changed for point", result.stderr)

    def test_stalled_and_disconnected_readers_check_prefixes_and_recover(self):
        proc = SimpleNamespace(pid=os.getpid())
        with patch.dict(FORMS, {q: q.encode() for q in BODIES}), patch.dict(BODIES, q14=BODIES["q14"] * 16):
            answers = {q: dict(wire_sha256=hashlib.sha256(body).hexdigest()) for q, body in BODIES.items()}
            reference = self.work / "q14.json"
            reference.write_bytes(BODIES["q14"])
            result = slow(self.work, proc, self.port, 2, 5000, answers)
            self.assertEqual(result["disconnects"], 12)
            self.assertEqual(len(result["held_rss_kib"]), 4)
            self.assertGreater(result["final_q14_ms"], 0)
            reference.write_bytes(b"!" + BODIES["q14"][1:])
            with self.assertRaisesRegex(RuntimeError, "incorrect partial response"):
                slow(self.work, proc, self.port, 1, 5000, answers)

    def test_nearest_rank_requires_enough_samples(self):
        self.assertNotIn("p95_ms", percentiles(range(19)))
        self.assertNotIn("p99_ms", percentiles(range(99)))
        values = percentiles(i * 1_000_000 for i in range(100, 0, -1))
        self.assertEqual(values, dict(count=100, p50_ms=50, p95_ms=95, p99_ms=99))


if __name__ == "__main__":
    unittest.main()
