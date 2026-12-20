#!/usr/bin/env python3
"""Check one complete SPARQL JSON SELECT body outside benchmark timing."""
import argparse
import codecs
from contextlib import closing, nullcontext
import hashlib
import json
from pathlib import Path
import re
import sys
import tempfile
import zlib

from select_runs import Rejected, Runs

DEFAULT_ROWS = 2_000_000
DEFAULT_BYTES = 512 << 20
DEFAULT_SCRATCH = 128 << 20
MAX_RECORD = 128 << 10
MAX_COLUMNS = 1024
CHUNK = 32 << 10


def require(condition, status="invalid_answer"):
    if not condition:
        raise Rejected(status)


def unique(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs))
    return result


def reject_constant(_):
    raise Rejected("invalid_answer")


def encode(item):
    return json.dumps(item, sort_keys=True, separators=(",", ":")).encode()


class Reader:
    """Parse the envelope incrementally. Decode at most one bounded binding at a time."""
    whitespace = re.compile(r"[ \t\r\n]*")

    def __init__(self, stream, max_bytes, max_rows):
        self.stream = stream
        self.max_bytes = max_bytes
        self.max_rows = max_rows
        self.utf8 = codecs.getincrementaldecoder("utf-8")()
        self.decoder = json.JSONDecoder(object_pairs_hook=unique, parse_constant=reject_constant)
        self.wire = hashlib.sha256()
        self.total = self.pos = self.rows = 0
        self.text = ""
        self.raw = None
        self.eof = False

    def refill(self):
        # Retain at most one partial record. Coalesce short reads to avoid
        # reparsing the whole record for each byte delivered by a pipe.
        block = bytearray()
        want = min(CHUNK, self.max_bytes + 1 - self.total)
        while len(block) < want:
            part = self.stream.read(want - len(block))
            if part is None:
                raise OSError("input would block")
            if part == b"":
                self.eof = True
                break
            block.extend(part)
        self.total += len(block)
        require(self.total <= self.max_bytes, "oversized_bytes")
        self.wire.update(block)
        self.text = self.text[self.pos:] + self.utf8.decode(block, final=self.eof)
        self.pos = 0

    def peek(self):
        while True:
            self.pos = self.whitespace.match(self.text, self.pos).end()
            if self.pos < len(self.text):
                return self.text[self.pos]
            if self.eof:
                return ""
            self.refill()

    def expect(self, char):
        require(self.peek() == char)
        self.pos += 1

    def value(self, first):
        require(self.peek() == first)
        while True:
            try:
                value, end = self.decoder.raw_decode(self.text, self.pos)
            except json.JSONDecodeError:
                require(not self.eof)
                require(len(self.text) - self.pos < MAX_RECORD, "oversized_record")
                self.refill()
                continue
            raw = self.text[self.pos:end]
            require(len(raw) <= MAX_RECORD and (raw.isascii() or len(raw.encode()) <= MAX_RECORD),
                    "oversized_record")
            self.pos = end
            self.raw = raw
            return value

    def members(self, allowed):
        self.expect("{")
        seen = set()
        while self.peek() != "}":
            if seen:
                self.expect(",")
            key = self.value('"')
            require(key in allowed and key not in seen)
            seen.add(key)
            self.expect(":")
            yield key
        self.pos += 1

    def bindings(self):
        self.expect("[")
        previous = None
        while self.peek() != "]":
            if previous is not None:
                self.expect(",")
            self.rows += 1
            require(self.rows <= self.max_rows, "oversized_rows")
            # A repeated full object can reuse validation and encoding. We
            # still check every delimiter and require EOF after the document.
            if previous is not None and self.peek() == "{" and self.text.startswith(self.raw, self.pos):
                self.pos += len(self.raw)
            else:
                previous = self.value("{")
                validate(previous)
            yield previous
        self.pos += 1


def validate(row):
    require(len(row) <= MAX_COLUMNS, "oversized_columns")
    for cell in row.values():
        require(isinstance(cell, dict))
        kind = cell.get("type")
        if kind == "bnode":
            raise Rejected("unsupported_bnode")
        if kind == "triple" or "its:dir" in cell:
            raise Rejected("unsupported_term")
        require(isinstance(cell.get("value"), str))
        extra = cell.keys() - {"type", "value"}
        if kind == "uri":
            require(not extra)
        else:
            require(kind == "literal" and extra in (set(), {"datatype"}, {"xml:lang"}))
            for k in extra:
                require(isinstance(cell[k], str) and cell[k])


def columns(head):
    names = head.get("vars")
    require(isinstance(names, list) and all(isinstance(x, str) and x for x in names))
    links = head.get("link", [])
    require(isinstance(links, list) and all(isinstance(x, str) for x in links))
    require(head.keys() <= {"vars", "link", "version"} and head.get("version", "1.1") in ("1.1", "1.2"))
    require(len(names) <= MAX_COLUMNS, "oversized_columns")
    require(len(set(names)) == len(names))
    return sorted(names)


def rows(names, bindings):
    allowed = set(names)
    previous = None
    for row in bindings:
        if previous is not row:
            require(row.keys() <= allowed)
            frame = encode([row.get(name) for name in names])
            previous = row
        yield frame, 1


def digest(names, bindings, runs, ordered, max_rows):
    # Match run_queries.canonical exactly, including its different JSON
    # separators for projection names and rows.
    h = hashlib.sha256(json.dumps(names).encode())
    entries = rows(names, bindings)
    if not ordered:
        entries = runs.sorted(entries)
    count = 0
    with closing(entries):
        for row, n in entries:
            count += n
            if n <= 0 or count > max_rows:
                raise OSError("invalid scratch count")
            frame = b"\n" + row
            step = max(1, CHUNK // len(frame))
            while n:
                copies = min(step, n)
                h.update(frame * copies)
                n -= copies
    return [count, h.hexdigest()]


def select(reader, runs, ordered, expected_names, qlever=False):
    names = answer = deferred = meta = None
    fields = {"head", "results"}
    if qlever:
        fields.add("meta")
    for key in reader.members(fields):
        if key == "meta":
            # The pinned QLever JSON writer appends a bounded diagnostic
            # object. Reject warnings, truncation and unknown extensions.
            meta = reader.value("{")
            require(meta.keys() == {"query-time-ms", "result-size-total", "warnings"})
            require(meta["warnings"] == [])
            for field in ("query-time-ms", "result-size-total"):
                require(type(meta[field]) is int and meta[field] >= 0)
            continue
        if key == "head":
            names = columns(reader.value("{"))
            require(expected_names is None or set(names) == expected_names)
            continue
        for field in reader.members({"bindings", "ordered", "distinct"}):
            if field != "bindings":
                first = reader.peek()
                require(first in ("t", "f") and isinstance(reader.value(first), bool))
            elif names is None:
                # JSON members may arrive in either order. Defer rows until
                # we know the projection, charging this file to the same cap.
                deferred = runs.write(encode(row) for row in reader.bindings())
            else:
                answer = digest(names, reader.bindings(), runs, ordered, reader.max_rows)
    require(names is not None and not reader.peek())
    if deferred is not None:
        with closing(runs.read(deferred)) as lines:
            answer = digest(names, map(json.loads, lines), runs, ordered, reader.max_rows)
        runs.remove(deferred)
    require(answer is not None and answer[0] == reader.rows)
    if qlever:
        require(meta is not None and meta["result-size-total"] == reader.rows)
    return answer


def verify(stream, *, ordered=False, max_rows=DEFAULT_ROWS, max_bytes=DEFAULT_BYTES,
           scratch_bytes=DEFAULT_SCRATCH, expected_names=None, qlever=False):
    with tempfile.TemporaryDirectory(prefix="select-") as root:
        reader = Reader(stream, max_bytes, max_rows)
        runs = Runs(Path(root), scratch_bytes)
        answer = select(reader, runs, ordered, expected_names, qlever)
        return dict(typed=answer, bytes=reader.total, wire_sha256=reader.wire.hexdigest(),
                    ordered=ordered, spill_bytes_peak=runs.peak)


def positive(value):
    n = int(value)
    if not 1 <= n < 2**63:
        raise argparse.ArgumentTypeError("expected a positive signed 64-bit integer")
    return n


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", help="raw response body, or - for stdin")
    parser.add_argument("--ordered", action="store_true", help="preserve row order")
    parser.add_argument("--expect", nargs=2, metavar=("ROWS", "SHA256"))
    parser.add_argument("--max-rows", type=positive, default=DEFAULT_ROWS)
    parser.add_argument("--max-bytes", type=positive, default=DEFAULT_BYTES)
    parser.add_argument("--scratch-bytes", type=positive, default=DEFAULT_SCRATCH)
    args = parser.parse_args(argv)
    expected = None
    if args.expect:
        n, sha = args.expect
        if not re.fullmatch("[0-9]{1,19}", n) or int(n) >= 2**63 or not re.fullmatch("[a-f0-9]{64}", sha):
            parser.error("expected a row count and lowercase SHA-256")
        expected = [int(n), sha]
    try:
        with (nullcontext(sys.stdin.buffer) if args.file == "-" else open(args.file, "rb")) as stream:
            result = verify(stream, ordered=args.ordered, max_rows=args.max_rows, max_bytes=args.max_bytes,
                            scratch_bytes=args.scratch_bytes)
        status = "computed"
        if expected is not None:
            status = "match" if result["typed"] == expected else "mismatch"
    except Rejected as exc:
        status, result = str(exc), {}
    except (OSError, EOFError, zlib.error):
        status, result = "io_error", {}
    except (ValueError, RecursionError):
        status, result = "invalid_answer", {}
    print(json.dumps(dict(status=status, **result), sort_keys=True))
    return {"computed": 0, "match": 0, "mismatch": 1}.get(status, 2)


if __name__ == "__main__":
    sys.exit(main())
