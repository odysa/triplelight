"""Adversarial framing, typed bag validation and fixed one-shot audit replay."""
from copy import deepcopy
from email.message import Message
import http.client
import io
import json
from pathlib import Path
import socket
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import http_recycle as fixture
import http_stream_audit as audit
import http_stream_verify as stream
from run_queries import canonical


def document(rows, names=("x", "y"), reverse=False):
    header = dict(head=dict(vars=names))
    data = dict(results=dict(bindings=rows))
    return json.dumps((data | header) if reverse else (header | data), separators=(",", ":")).encode()


def message(body):
    return (b"HTTP/1.1 200 OK\r\nContent-Type: application/sparql-results+json\r\n"
            b"Content-Length: " + str(len(body)).encode() + b"\r\n\r\n" + body)


def chunked(body, step=17):
    raw = b"HTTP/1.1 200 OK\r\nContent-Type: application/sparql-results+json\r\nTransfer-Encoding: chunked\r\n\r\n"
    for i in range(0, len(body), step):
        part = body[i:i + step]
        raw += f"{len(part):x}\r\n".encode() + part + b"\r\n"
    return raw + b"0\r\n\r\n"


def probe(wire, answer, *, blocked=False, **budgets):
    # Local connected pair. Keep one peer open for the stalled-body test.
    server, client = socket.socketpair()
    with server, client:
        server.sendall(wire)
        if not blocked:
            server.shutdown(socket.SHUT_WR)
        with http.client.HTTPResponse(client) as response:
            response.begin()
            with (patch.object(http.client.HTTPConnection, "request"),
                  patch.object(http.client.HTTPConnection, "getresponse", return_value=response)):
                params = dict(audit.BUDGETS, normal_bytes=64, verify_bytes=4096, normal_rows=2, verify_rows=8)
                params.update(budgets)
                return stream.exchange(1, b"test", {"x", "y"}, answer, params)


class Streaming(unittest.TestCase):
    def setUp(self):
        self.values = [{"x": {"type": "uri", "value": "urn:t"}},
                       {"y": {"type": "literal", "value": "cat", "xml:lang": "en"}},
                       {"x": {"type": "literal", "value": "1", "datatype": "urn:int"}}]
        self.values.append(deepcopy(self.values[0]))
        self.body = document(self.values)
        self.answer = canonical(self.body, False)

    def test_both_framings_member_order_and_multiplicity(self):
        changed = document(self.values[::-1], names=("y", "x"), reverse=True)
        for wire, boundary in ((message(changed), 0), (chunked(changed), 51), (chunked(changed, 1), 64)):
            stats = probe(wire, self.answer)
            self.assertEqual(stats["status"], "verified")
            self.assertEqual(stats["normal_limit"], "oversized_bytes")
            self.assertEqual(stats["frame_boundary"], boundary)
            self.assertTrue(stats["terminal"])
            self.assertEqual(stats["typed"], self.answer)
            self.assertGreater(stats["spill_bytes_peak"], 0)
        altered = document(self.values[:-1] + [self.values[1]])
        result = probe(chunked(altered), self.answer)
        self.assertEqual(result["typed"][0], self.answer[0])
        self.assertEqual(result["status"], "mismatch")

    def test_fail_closed_even_after_the_normal_cap(self):
        broken = chunked(self.body)
        cases = [(broken[:-1], "incomplete_or_io_error"), (broken[:-8] + b"XXX", "incomplete_or_io_error"),
                 (message(self.body)[:-2], "incomplete_or_io_error"),
                 (message(self.body[:-1]), "invalid_answer"), (chunked(self.body + b"!"), "invalid_answer"),
                 (message(self.body.replace(b'"type":"uri"', b'"type":"bnode"')), "unsupported_bnode"),
                 (message(document(self.values, names=("a", "y"))), "invalid_answer"),
                 (message(self.body.replace(b'"x":', b'"x":{},"x":', 1)), "invalid_answer")]
        for wire, status in cases:
            with self.subTest(status=status):
                result = probe(wire, self.answer)
                self.assertEqual(result["normal_limit"], "oversized_bytes")
                self.assertEqual(result["status"], status)
                self.assertNotIn("typed", result)

    def test_stalled_after_cap_and_oversized_request(self):
        result = probe(message(self.body)[:-2], self.answer, blocked=True, deadline_s=0.03)
        self.assertEqual(result["status"], "client_timeout")
        self.assertEqual(result["normal_limit"], "oversized_bytes")
        self.assertNotIn("typed", result)
        self.assertEqual(stream.exchange(1, b"abc", set(), self.answer, {"request_bytes": 2}),
                         {"status": "request_limit"})

    def test_row_and_scratch_and_crossing_frame_limits(self):
        wire = message(self.body)
        limit = len(self.body)
        result = probe(wire, self.answer, normal_bytes=limit, verify_bytes=limit)
        self.assertEqual(result["normal_limit"], "oversized_rows")
        self.assertIsNone(result["frame_boundary"])
        for status, options in [("verification_byte_limit", {"verify_bytes": limit - 1}),
                                ("oversized_rows", {"verify_rows": 3})]:
            for raw in (wire, chunked(self.body)):
                failed = probe(raw, self.answer, **options)
                self.assertEqual(failed["status"], status)
                self.assertNotIn("typed", failed)
        tiny = probe(message(document(self.values, reverse=True)), self.answer, scratch_bytes=1)
        self.assertEqual(tiny["status"], "scratch_limit")
        self.assertNotIn("typed", tiny)

    def test_large_bag_uses_external_merge(self):
        raw, expected = fixture.reference("scan")
        headers = Message()
        headers["Content-Type"] = "application/sparql-results+json"
        headers["Content-Length"] = str(len(raw))
        response = SimpleNamespace(headers=headers, fp=io.BytesIO(raw), status=200)
        result = {}
        outcome = stream.validate(response, {"s", "o"}, expected, dict(audit.BUDGETS, normal_bytes=1024), result)
        self.assertEqual(outcome, "verified")
        self.assertEqual(result["typed"], expected)
        self.assertGreater(result["spill_bytes_peak"], 0)
        self.assertEqual(result["frame_boundary"], 0)
        self.assertTrue(result["terminal"])

    def test_reject_other_media_types_and_errors(self):
        for header, replacement, status in [(b"application/sparql-results+json", b"application/json", "media_type"),
                                            (b"200 OK", b"500 Error", "http_error")]:
            stats = probe(message(self.body).replace(header, replacement), self.answer)
            self.assertEqual(stats["status"], status)
            self.assertNotIn("typed", stats)

    def test_published_capture(self):
        path = Path(__file__).resolve().parents[2] / "results/crj-http-stream/verified.json"
        raw = path.read_bytes()
        self.assertEqual(audit.digest(raw), "210494d6d32f1ace6b14f1a8a025748543e98fb40b7fca2222f23b8510b8a84c")
        data = audit.parse(raw)
        audit.verify(data)
        same_server = audit.parse((path.parents[1] / "crj-http-recycle/report.json").read_bytes())
        self.assertEqual(data["binary_sha256"], same_server["binary_sha256"])
        for key, value in [("frame_boundary", None), ("normal_limit", "within_limits"),
                           ("terminal", False), ("spill_bytes_peak", 1 << 30),
                           ("typed", [709993, "0" * 64]), ("bytes", data["response"]["bytes"] - 1)]:
            changed = deepcopy(data)
            changed["response"][key] = value
            with self.assertRaises(ValueError):
                audit.verify(changed)
        data["dispatch"][0]["edges"] += 1
        with self.assertRaisesRegex(ValueError, "meeting work drift"):
            audit.verify(data)


if __name__ == "__main__":
    unittest.main()
