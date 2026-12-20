"""Run with python3 bench/vldb/test_verify_select.py. Invented response bodies only."""
import contextlib
import hashlib
import io
import json
from pathlib import Path
import random
import tempfile
import unittest
from unittest.mock import patch

from run_queries import canonical
import select_runs
import verify_select as check


def body(names, rows, *, reverse=False, ascii_only=False):
    head = {"vars": names, "link": ["https://e/metadata"]}
    doc = [("head", head), ("results", {"bindings": rows, "ordered": False, "distinct": False})]
    if reverse:
        doc.reverse()
    return json.dumps(dict(doc), ensure_ascii=ascii_only).encode()


def literal(value, **fields):
    return {"value": value, "type": "literal", **fields}


class Short(io.BytesIO):
    def read(self, n):
        return super().read(min(3, n))


class Verifier(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        patcher = patch.object(tempfile, "tempdir", str(self.root))
        patcher.start()
        self.addCleanup(patcher.stop)

    def agree(self, data, ordered=False, **limits):
        result = check.verify(Short(data), ordered=ordered, **limits)
        self.assertEqual(result["typed"], canonical(data, ordered))
        self.assertEqual(result["bytes"], len(data))
        self.assertEqual(result["wire_sha256"], hashlib.sha256(data).hexdigest())
        self.assertFalse(list(self.root.iterdir()))
        return result

    def reject(self, data, reason="invalid_answer", **limits):
        with self.assertRaisesRegex(check.Rejected, "^" + reason + "$"):
            check.verify(io.BytesIO(data), **limits)
        self.assertFalse(list(self.root.iterdir()))

    @patch.object(check, "CHUNK", 37)
    def test_fragmented_typed_answers_match_current_canonical(self):
        rng = random.Random(1308)
        terms = [{"type": "uri", "value": "https://e/雪"}, literal(""), literal('"\t\n\\\0💡é e\u0301'),
                 literal("0042", datatype="https://e/integer"), literal("有", **{"xml:lang": "zh-Hant"})]
        for i in range(64):
            names = ["z", "X", "é", "x", "🙂"][:i % 6]
            pool = [{k: rng.choice(terms) for k in names if rng.randrange(3)} for _ in range(9)]
            rows = [rng.choice(pool) for _ in range(rng.randrange(35))]
            data = body(names, rows, reverse=i % 2, ascii_only=i % 3 == 0)
            self.agree(data)
            self.agree(data, ordered=True)
        for rows in ([], [{}], [{}] * 150):
            self.agree(body([], rows))

    @patch.object(select_runs, "RUN_BYTES", 600)
    def test_multiple_merge_levels_and_live_spill_cap(self):
        # The same lexical values recur across runs. A header-last replay
        # must fit alongside the merged output and the runs it replaces.
        rows = [{"x": literal(str(i * 31 % 43))} for i in range(157)]
        data = body(["x"], rows, reverse=True)
        peak = self.agree(data)["spill_bytes_peak"]
        self.assertGreater(peak, 1)
        self.agree(data, scratch_bytes=peak)
        self.reject(data, "scratch_limit", scratch_bytes=peak - 1)
        first = body(["x"], rows)
        self.assertEqual(self.agree(first, ordered=True, scratch_bytes=1)["spill_bytes_peak"], 0)
        self.reject(first, "scratch_limit", scratch_bytes=1)

    def test_limits_are_inclusive_and_count_utf8_bytes(self):
        cell = {"x": literal("é" * 53)}
        payload = body(["x"], [cell] * 2)
        size = len(json.dumps(cell, ensure_ascii=False).encode())
        with patch.object(check, "MAX_RECORD", size):
            self.agree(payload, max_rows=2, max_bytes=len(payload))
        with patch.object(check, "MAX_RECORD", size - 1):
            self.reject(payload, "oversized_record")
        self.reject(payload, "oversized_rows", max_rows=1)
        self.reject(payload, "oversized_bytes", max_bytes=len(payload) - 1)
        self.reject(body([str(i) for i in range(1025)], []), "oversized_columns")

    def test_unterminated_giant_value_stops_after_one_window(self):
        class Endless:
            read_bytes = 0

            def read(inner, n):
                self.assertTrue(0 < n <= check.CHUNK)
                prefix = b'{"results":{"bindings":[{"x":{"value":"' if not inner.read_bytes else b""
                inner.read_bytes += n
                return prefix + b"a" * (n - len(prefix))

        stream = Endless()
        with self.assertRaisesRegex(check.Rejected, "oversized_record"):
            check.verify(stream)
        self.assertLessEqual(stream.read_bytes, check.MAX_RECORD + check.CHUNK)
        self.assertFalse(list(self.root.iterdir()))

    @patch.object(check, "CHUNK", 1024)
    @patch.object(select_runs, "RUN_BYTES", 640)
    def test_failed_read_after_spilling_abandons_the_answer(self):
        class Broken(io.BytesIO):
            def read(self, n):
                if self.tell() >= 2048:
                    raise OSError("reader closed")
                return super().read(n)

        stream = Broken(body(["x"], [{"x": literal(str(i))} for i in range(200)]))
        out = io.StringIO()
        with patch.object(check.sys, "stdin", buffer=stream), contextlib.redirect_stdout(out):
            self.assertEqual(check.main(["-"]), 2)
        self.assertEqual(json.loads(out.getvalue()), {"status": "io_error"})
        self.assertFalse(list(self.root.iterdir()))

    def test_nonblocking_read_is_not_end_of_input(self):
        class Stalled(io.BytesIO):
            def read(self, n):
                return super().read(n) or None

        with self.assertRaises(OSError):
            check.verify(Stalled(body([], [{}])))

    def test_rejection_never_returns_a_partial_digest(self):
        data = body(["x"], [{"x": literal("a")}] * 2)
        # Include malformed suffixes after an identical second binding.
        for end in range(len(data)):
            self.reject(data[:end])
        for bad in (data + b"{}", data.replace(b"}]", b"}0]"),
                    data.replace(b'"type"', b'"type":"literal","type"'),
                    data.replace(b'"vars"', b'"vars":[],"vars"'),
                    data.replace(b'"bindings"', b'"bindings":[],"bindings"'),
                    data.replace(b'"head"', b'"head":{},"head"'),
                    data.replace(b'"ordered": false', b'"ordered": 0'),
                    body(["x", "x"], []), body(["x"], [{"other": literal("a")}], reverse=True)):
            self.reject(bad)
        for bad in (None, 1, literal(True), literal("x", datatype=""),
                    literal("x", datatype="d", **{"xml:lang": "en"}), {"type": "uri", "value": "v", "x": 1}):
            self.reject(body(["x"], [{"x": bad}]))
        for kind in ("bnode", "triple"):
            status = "unsupported_bnode" if kind == "bnode" else "unsupported_term"
            self.reject(body(["x"], [{"x": {"type": kind, "value": "v"}}]), status)

    def cli(self, data, args, code, status):
        out = io.StringIO()
        with patch.object(check.sys, "stdin", buffer=io.BytesIO(data)), contextlib.redirect_stdout(out):
            self.assertEqual(check.main(args), code)
        result = json.loads(out.getvalue())
        self.assertEqual(result["status"], status)
        if code == 2:
            self.assertEqual(result, {"status": status})
        return result

    def test_cli_file_stdin_comparison_and_failures(self):
        payload = body(["x"], [{}, {"x": literal("private")}])
        expected = list(map(str, canonical(payload, False)))
        path = self.root / "result.json"
        path.write_bytes(payload)
        self.cli(payload, [str(path)], 0, "computed")
        self.cli(payload, ["-", "--expect", *expected], 0, "match")
        self.cli(payload, ["-", "--expect", "1", expected[1]], 1, "mismatch")
        self.cli(payload, ["-", "--expect", "2", "0" * 64], 1, "mismatch")
        self.cli(payload, ["-", "--max-rows", "1"], 2, "oversized_rows")
        self.cli(payload, [str(self.root / "absent")], 2, "io_error")
        self.cli(payload + b"\xff", ["-"], 2, "invalid_answer")
        for flag in (["--expect", "1", "short"], ["--max-bytes", "0"], ["--scratch-bytes", "-1"]):
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                check.main(["-", *flag])


if __name__ == "__main__":
    unittest.main()
