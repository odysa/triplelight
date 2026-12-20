"""Test complete transport boundaries independently of JSON syntax."""
import http.client
import io
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import worker
from test_protocol import body


class Framing(unittest.TestCase):
    def post(self, headers, payload, cap=4096):
        raw = b"HTTP/1.1 200 OK\r\nContent-Type: application/sparql-results+json\r\n"
        raw += headers + b"\r\n" + payload
        response = http.client.HTTPResponse(SimpleNamespace(makefile=lambda _: io.BytesIO(raw)))
        response.begin()
        with patch("worker.http.client.HTTPConnection") as connect:
            connect.return_value.getresponse.return_value = response
            try:
                return worker.post(80, b"request", cap, 1)
            finally:
                self.assertTrue(response.isclosed())
                connect.return_value.close.assert_called_once()

    def test_every_body_cut_including_the_terminal_chunk(self):
        data = body([], [{}]) + b" \n"
        size = str(len(data)).encode()
        chunked = b"00001\r\n" + data[:1] + b"\r\n" + b"%x\r\n" % (len(data) - 1) + data[1:] + b"\r\n0\r\n\r\n"
        for header, wire in [(b"Content-Length: " + size + b"\r\n", data),
                             (b"Transfer-Encoding: chunked\r\n", chunked)]:
            status, answer = self.post(header, wire, len(data))
            self.assertEqual((status["status"], answer), ("ok", data))
            with self.assertRaises(worker.Oversized):
                self.post(header, wire, len(data) - 1)
            for i in range(len(wire)):
                with self.subTest(header=header, cut=i), self.assertRaises(EOFError):
                    self.post(header, wire[:i])

    def test_ambiguous_or_malformed_frames(self):
        length = b"Content-Length: 2\r\n"
        chunked = b"Transfer-Encoding: chunked\r\n"
        for header in (b"", length * 2, length + chunked, chunked * 2, b"Content-Length: +2\r\n",
                       b"Content-Encoding: gzip\r\n" + length, b"Transfer-Encoding: identity\r\n"):
            with self.subTest(header=header), self.assertRaises(ValueError):
                self.post(header, b"{}")
        for payload in (b"2\r\n{}xx0\r\n\r\n", b"2\r\n{}\r\n0\n\r\n", b"2;ext\r\n{}\r\n0\r\n\r\n",
                        b"2\r\n{}\r\n0\r\nFoo: bar\r\n\r\n"):
            with self.subTest(payload=payload), self.assertRaises(EOFError):
                self.post(chunked, payload)

    def test_pipe_requires_every_announced_byte_even_for_valid_json(self):
        raw = body([], []) + b"  "
        for size in range(len(raw) + 1):
            with self.subTest(size=size):
                frame = b"ok 0 0 %d\n" % len(raw) + raw[:size]
                process = SimpleNamespace(stdin=io.BytesIO(), stdout=io.BytesIO(frame))
                if size == len(raw):
                    self.assertEqual(worker.embedded(process, b"request", size)[1], raw)
                else:
                    with self.assertRaises(EOFError):
                        worker.embedded(process, b"request", len(raw))


if __name__ == "__main__":
    unittest.main()
