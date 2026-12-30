"""Bounded framing shared by the local collector and offline byte replay."""
from collections import Counter
from decimal import Decimal, InvalidOperation
import io
import json
import re

from spec import LIMITS, TRIPLES, need, sha

LIMIT = LIMITS["bytes"]
MAX_FRAME = LIMIT + (32 << 10)
STATUSES = {"ok", "timeout", "memory_limit", "unsupported", "syntax", "storage_error", "error",
            "unexpected_result", "oversized_rows", "oversized_bytes"}
XSD = "http://www.w3.org/2001/XMLSchema#"


class FrameError(ValueError):
    pass


def expect(test):
    if not test:
        raise FrameError("malformed_frame")


class Recorder:
    def __init__(self):
        self.raw = bytearray()
        self.stream = None

    def take(self, length, *, line=False, eof=False):
        if not 0 <= length <= MAX_FRAME:
            raise FrameError("wire_limit")
        available = MAX_FRAME - len(self.raw)
        if length > available and not line:
            raise FrameError("wire_limit")
        buf = (self.stream.readline(min(length, available)) if line else self.stream.read(length))
        self.raw.extend(buf)
        if len(self.raw) >= MAX_FRAME:
            raise FrameError("wire_limit")
        if line and not buf.endswith(b"\n"):
            raise FrameError("line_limit" if len(buf) == length else "truncated_frame")
        if not line and not eof and len(buf) != length:
            raise FrameError("truncated_frame")
        return buf

    def ids(self, ready):
        header = self.take(512, line=True)
        if ready:
            expect(header == f"ready {TRIPLES}\n".encode())
            return dict(status="ready", rows=TRIPLES), b""
        m = re.fullmatch(rb"([a-z_]+) (0|[1-9][0-9]{0,19}) (0|[1-9][0-9]{0,19}) (0|[1-9][0-9]{0,19})\n",
                         header)
        expect(m is not None)
        status = m[1].decode()
        ns, rows, size = map(int, m.groups()[1:])
        expect(status in STATUSES and size <= LIMIT and (status == "ok") == bool(size))
        if status == "oversized_rows":
            expect(rows > LIMITS["rows"])
        elif status != "ok":
            expect(status in ("storage_error", "oversized_bytes") or rows == 0)
        else:
            expect(rows <= LIMITS["rows"])
        return dict(status=status, ids_ns=ns, rows=rows), self.take(size)

    def line(self):
        data = self.take(8192, line=True)
        expect(data.endswith(b"\r\n"))
        return data[:-2]

    def chunks(self):
        body = bytearray()
        while True:
            line = self.line()
            expect(re.fullmatch(rb"[0-9a-fA-F]{1,16}", line))
            length = int(line, 16)
            if not length:
                expect(self.line() == b"")  # no trailers in this protocol
                return bytes(body)
            if length > LIMIT - len(body):
                raise FrameError("wire_limit")
            body.extend(self.take(length))
            expect(self.take(2) == b"\r\n")

    def http(self):
        status = re.fullmatch(rb"HTTP/1\.[01] ([2-5][0-9]{2})(?: [^\r\n]*)?", self.line())
        expect(status is not None)
        code = int(status[1])
        headers = {}
        while line := self.line():
            key, sep, value = line.partition(b":")
            key = key.lower()
            expect(sep and re.fullmatch(rb"[a-z0-9-]+", key))
            if key in (b"content-type", b"content-length", b"transfer-encoding", b"content-encoding"):
                expect(key not in headers)
                headers[key] = value.strip().lower()
        expect(b"content-encoding" not in headers)
        length = headers.get(b"content-length")
        if b"transfer-encoding" in headers:
            expect(length is None and headers[b"transfer-encoding"] == b"chunked")
            body = self.chunks()
            framing = "chunked"
        elif length is not None:
            expect(re.fullmatch(rb"[0-9]{1,16}", length))
            if int(length) > LIMIT:
                raise FrameError("wire_limit")
            body = self.take(int(length))
            framing = "fixed"
        else:
            body = self.take(LIMIT+1, eof=True)
            if len(body) > LIMIT:
                raise FrameError("wire_limit")
            framing = "eof"
        ct = headers.get(b"content-type", b"").split(b";", 1)[0].strip()
        recognized = ct in (b"application/sparql-results+json", b"application/json")
        status = ("ok" if recognized else "wrong_media") if code == 200 else f"http_{code}"
        return dict(status=status, http_code=code, json_media=recognized, framing=framing), body

    def decode(self, stream, mode, ready):
        self.stream = stream
        return self.ids(ready) if mode == "ids" else self.http()


def replay(data, mode, ready):
    capture = Recorder()
    stream = io.BytesIO(data)
    decoded = capture.decode(stream, mode, ready)
    need(not stream.read(1), "surplus frame")
    return decoded


def diagnosis(body, expected):
    """Explain an invalid scalar. Never changes the predeclared typed grade."""
    import judge
    try:
        value = json.loads(body.decode("utf-8"), object_pairs_hook=judge.unique,
                           parse_constant=judge.invalid_constant)
        if value["head"]["vars"] != ["answer"]:
            return "projection"
        rows = value["results"]["bindings"]
        if not isinstance(rows, list):
            return "bindings_shape"
        if len(rows) != 1:
            return "zero_rows" if not rows else "multiple_rows"
        if rows[0] == {}:
            return "unbound"
        token = rows[0]["answer"]
        if token.get("type") != "literal":
            return "nonliteral"
        kind = token.get("datatype")
        text = token.get("value")
        if not isinstance(text, str) or len(text) > 128:
            return "bad_lexical"
        if kind == XSD+"integer":
            return "integer_lexical" if not re.fullmatch("[+-]?[0-9]+", text) else "result_shape"
        if kind in (XSD+"double", XSD+"float"):
            return "floating_type"
        if kind == XSD+"decimal" or kind is None:
            label = "decimal" if kind else "untyped"
            if re.fullmatch(r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)", text):
                return label + ("_same_digits" if Decimal(text) == expected else "_different_value")
            return label+"_invalid_lexical"
        return "other_datatype"
    except (InvalidOperation, AttributeError, KeyError, IndexError, TypeError, ValueError, RecursionError):
        return "malformed_json_or_shape"


def grade(parsed, body, expected):
    import judge
    status = parsed["status"]
    out = dict(parsed, bytes=len(body), body_sha256=sha(body), grade="incomplete", reason=None,
               value=None)
    if status == "ready":
        out.update(grade="ready")
    elif status == "ok":
        mark, observed = judge.evaluate(body, expected)
        out.update(grade=mark, value=observed)
        if mark == "invalid_result":
            out["reason"] = diagnosis(body, expected)
        if "rows" in parsed and parsed["rows"] != 1:
            out.update(grade="invalid_result", reason="id_row_count")
    return out


def trace(raw):
    strategies = Counter()
    rows = 0
    invalid = 0
    for line in raw.splitlines(keepends=True):
        if line.startswith(b"plan_trace"):
            m = re.fullmatch(rb"plan_trace strategy=([A-Za-z0-9_-]{1,96}) patterns=([0-9]+) "
                             rb"in=([0-9]+) out=([0-9]+) us=([0-9]+)[^\r\n]*\n", line)
            if m:
                strategies[m[1].decode()] += 1
                rows += int(m[4])
            else:
                invalid += 1
    return dict(strategies=dict(strategies), bgp_out_sum=rows, invalid_lines=invalid)
