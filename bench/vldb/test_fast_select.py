"""Differential checks for the optional Rust fast path, using invented answers only."""
import hashlib
import io
import json
import os
from pathlib import Path
import random
import tempfile
import unittest
from unittest.mock import patch

import fast_select as fast
from run_queries import canonical
import verify_select as check


def uri(value):
    return {"type": "uri", "value": value}


def body(names, rows, *, version=False):
    head = {"vars": names}
    if version:
        head["version"] = "1.2"
    return json.dumps({"head": head, "results": {"bindings": rows}},
                      separators=(",", ":"), ensure_ascii=False).encode()


@unittest.skipUnless(os.getenv("IRI_VERIFY"), "set IRI_VERIFY to the release binary")
class Fast(unittest.TestCase):
    def setUp(self):
        self.binary = Path(os.environ["IRI_VERIFY"]).resolve()
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        patcher = patch.object(tempfile, "tempdir", str(self.root))
        patcher.start()
        self.addCleanup(patcher.stop)

    def agree(self, data, ordered=False, backend="iri-verify-v1"):
        got = fast.verify(data, ordered, binary=self.binary)
        self.assertEqual(got["backend"], backend)
        want = check.verify(io.BytesIO(data), ordered=ordered)
        self.assertEqual(got["typed"], canonical(data, ordered))
        for key in ("wire_sha256", "ordered", "typed", "bytes"):
            self.assertEqual(got[key], want[key])
        self.assertFalse(list(self.root.iterdir()))

    def test_dense_adversarial_values_duplicates_and_projection_order(self):
        rng = random.Random(1559)
        pool = ["urn:a", "urn:a!", "urn:a#", "urn:a/", "urn:z", "urn:x}}", "urn:[,]", "urn:a/long/common/00", "urn:a/long/common/01"]
        for width in [1, 2, 3, 8, 16]:
            names = [f"var{i}" for i in reversed(range(width))]
            for n in (0, 1, 11, 450):
                rows = [{name: uri(rng.choice(pool)) for name in names} for _ in range(n)]
                rows += rows[:20]
                data = body(names, rows, version=n % 2 == 1)
                self.agree(data)
                self.agree(data, True)
        data = body(["x"], [{"x": uri(v)} for v in ["urn:a", "urn:a!", "urn:a", "urn:a#"]])
        self.assertNotEqual(canonical(data, False), canonical(data, True))
        self.agree(data)

    def test_plain_ascii_and_every_record_boundary(self):
        values = "".join(chr(i) for i in range(32, 127) if i not in (34, 92))
        self.agree(body(["x !"], [{"x !": uri(values)}]))
        base = body(["x"], [{"x": uri("")}])
        size = len(base) - base.index(b'{"x":{') - len(b"]}}")
        limit = "s" * (check.MAX_RECORD - size)
        data = body(["x"], [{"x": uri(limit)}] * 4)
        self.agree(data)
        with self.assertRaisesRegex(check.Rejected, "oversized_record"):
            fast.verify(body(["x"], [{"x": uri(limit + "z")}]), False, binary=self.binary)
        source = self.root / "capture.json"
        source.write_bytes(data)
        self.assertEqual(fast.canonical(source, False, binary=self.binary), canonical(data, False))
        self.assertEqual(list(self.root.iterdir()), [source])

    def test_rewind_into_generic_parser(self):
        special = ['"\\', "\x7f", "\x00", "\n", "雪", "💡"]
        for value in special:
            self.agree(body(["x"], [{"x": uri(value)}]), backend="verify_select")
        names = [str(i) for i in range(17)]
        for data in (body(["é"], [{"é": uri("urn:a")}]), body([], [{}, {}]),
                     body(["a"], [{"a": {"value": "urn:a", "type": "uri"}}]),
                     body(names, [{n: uri(n) for n in names}]),
                     body(["x"], [{}]), body(["x"], []) + b" \n",
                     body(["x"], [{"x": uri("urn:a")}] * 8000 +
                          [{"x": {"type": "literal", "value": "0042", "datatype": "urn:int"}}])):
            self.agree(data, backend="verify_select")
            source = self.root / "capture.json"
            source.write_bytes(data)
            self.assertEqual(fast.canonical(source, True, binary=self.binary), canonical(data, True))
            source.unlink()

    def test_all_body_cuts_and_malformed_shapes_are_rejected(self):
        data = body(["x"], [{"x": uri("a")}, {"x": uri("b")}])
        for end in range(len(data)):
            with self.assertRaises(check.Rejected):
                fast.verify(data[:end], False, binary=self.binary)
        for bad in (data + b"{}", data + b"\xff", data[:-3] + b",]}}",
                    data.replace(b'"vars"', b'"vars":[],"vars"'), body(["x", "x"], []),
                    data.replace(b'"type"', b'"type":"uri","type"'),
                    data.replace(b'"value"', b'"extra"'), data.replace(b'"x":', b'"y":'),
                    data.replace(b'"uri"', b'"bnode"'), data.replace(b'"uri"', b'"triple"'),
                    data.replace(b'"a"', b'"a\n"'), data.replace(b'"a"', b'"a\xff"'),
                    data.replace(b'},{"x"', b', "x"')):
            with self.assertRaises(check.Rejected):
                fast.verify(bad, False, binary=self.binary)

    def test_mutations_match_strict_validation(self):
        rng = random.Random(2743)
        source = body(["z", "x"], [{"z": uri("urn:p"), "x": uri("urn:x")}])
        for _ in range(150):
            pos = rng.randrange(len(source))
            data = source[:pos] + bytes([rng.randrange(256)]) + source[pos + 1:]
            try:
                verified = check.verify(io.BytesIO(data))
            except (ValueError, check.Rejected, RecursionError):
                with self.assertRaises(check.Rejected):
                    fast.verify(data, False, binary=self.binary)
            else:
                self.assertEqual(fast.canonical(data, False, binary=self.binary), verified["typed"])

    def test_prefix_spill_boundary_and_late_fallback_use_bounded_scratch(self):
        path = self.root / "wide.json"
        prefix = b'{"type":"uri","value":"urn:' + b"a" * 130000
        expected = hashlib.sha256(b'["x"]')
        with path.open("wb") as out:
            out.write(b'{"head":{"vars":["x"]},"results":{"bindings":[')
            for i in range(260):
                if i:
                    out.write(b",")
                out.write(b'{"x":' + prefix + b'%03d"}}' % (259 - i))
                expected.update(b'\n[' + prefix + b'%03d"}]' % i)
            out.write(b"]}}")
        result = fast.verify(path, False, binary=self.binary)
        self.assertEqual(result["backend"], "iri-verify-v1")
        self.assertEqual(result["typed"], [260, expected.hexdigest()])
        peak = result["spill_bytes_peak"]
        self.assertGreater(peak, 1)
        self.assertEqual(fast.verify(path, False, binary=self.binary, scratch_bytes=peak), result)
        with self.assertRaisesRegex(check.Rejected, "scratch_limit"):
            fast.verify(path, False, binary=self.binary, scratch_bytes=1)
        with path.open("ab") as out:
            out.write(b"\n")
        again = fast.verify(path, False, binary=self.binary)
        self.assertEqual(again["backend"], "verify_select")
        self.assertEqual(again["typed"], result["typed"])
        self.assertEqual(list(self.root.iterdir()), [path])

    def test_rows_bytes_and_worker_failures(self):
        data = body(["x"], [{"x": uri("urn:a")}] * 6)
        receipt = fast.verify(data, True, binary=self.binary, max_bytes=len(data), max_rows=6)
        self.assertEqual(receipt["wire_sha256"], hashlib.sha256(data).hexdigest())
        for name, value in (("max_rows", 5), ("max_bytes", len(data) - 1)):
            with self.assertRaisesRegex(check.Rejected, name.replace("max", "oversized")):
                fast.verify(data, False, binary=self.binary, **{name: value})
        with patch.object(fast.subprocess, "run") as invoke:
            def emit(*_, stdout, **kwargs):
                stdout.write(output)
                return invoke.return_value

            invoke.side_effect = emit
            wrong_size = b"6 " + b"0" * 64 + b" 1 " + b"0" * 64 + b" 0\n"
            for code, output in [(0, b""), (0, wrong_size), (1, b"unexpected"), (2, b"io_error\n"),
                                 (3, wrong_size)]:
                invoke.return_value.returncode = code
                with self.assertRaises(OSError):
                    fast.verify(data, False, binary=self.binary)


if __name__ == "__main__":
    unittest.main()
