"""Untimed, bounded verification on a dedicated connection outside normal coverage."""
import http.client

import framed
from worker import DeadlineExceeded, deadline
from audit_pack import same
import verify_select


class Frames:
    """Feed one strict HTTP message to the incremental SELECT parser."""

    def __init__(self, response, normal_bytes, verify_bytes):
        if not 0 < normal_bytes <= verify_bytes:
            raise ValueError("invalid frame budgets")
        self.received = 0
        self.crossing = None
        self.complete = False
        self.pending = memoryview(b"")

        def expand():
            # The frame parser calls this before consuming the first
            # crossing frame. The full frame counts toward verification.
            self.crossing = self.received
            return verify_bytes - self.received

        self.parts = framed.blocks(response, normal_bytes, overflow=expand)

    def read(self, n):
        if not 0 < n <= verify_select.CHUNK:
            raise ValueError("unbounded parser read")
        if not self.pending:
            part = next(self.parts, None)
            if part is None:
                self.complete = True
                return b""
            self.received += len(part)
            self.pending = memoryview(part)
        result = self.pending[:n]
        self.pending = self.pending[n:]
        return result


def validate(response, variables, reference, budgets, record):
    record["http_status"] = response.status
    if response.status != 200:
        return "http_error"
    if response.headers.get_content_type() != "application/sparql-results+json":
        return "media_type"
    stream = Frames(response, budgets["normal_bytes"], budgets["verify_bytes"])
    try:
        answer = verify_select.verify(stream, expected_names=set(variables), max_rows=budgets["verify_rows"],
                                      max_bytes=budgets["verify_bytes"], scratch_bytes=budgets["scratch_bytes"])
    finally:
        record.update(received_bytes=stream.received, frame_boundary=stream.crossing, terminal=stream.complete)
        if stream.crossing is not None:
            record["normal_limit"] = "oversized_bytes"
    if not stream.complete or stream.received != answer["bytes"]:
        return "incomplete"
    if stream.crossing is None:
        record["normal_limit"] = "oversized_rows" if answer["typed"][0] > budgets["normal_rows"] else "within_limits"
    record.update(answer)
    return "verified" if same(answer["typed"], reference) else "mismatch"


def exchange(port, query, variables, reference, budgets):
    """The absolute deadline covers HTTP, external sorting and answer checking together."""
    if not 0 < len(query) <= budgets["request_bytes"]:
        return {"status": "request_limit"}
    seconds = budgets["deadline_s"]
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=seconds)
    record = {}
    try:
        with deadline(seconds):
            conn.request("POST", "/sparql", query, {
                "Accept": "application/sparql-results+json", "Content-Type": "application/sparql-query",
                "Connection": "close"})
            with conn.getresponse() as response:
                status = validate(response, variables, reference, budgets, record)
    except (DeadlineExceeded, TimeoutError):
        status = "client_timeout"
    except framed.Oversized:
        status = "verification_byte_limit"
    except verify_select.Rejected as error:
        status = str(error)
    except (ValueError, RecursionError):
        status = "invalid_frame_or_answer"
    except (EOFError, OSError, http.client.HTTPException):
        status = "incomplete_or_io_error"
    finally:
        conn.close()
    if status not in ("verified", "mismatch"):
        for key in ("typed", "ordered", "wire_sha256", "bytes", "spill_bytes_peak"):
            record.pop(key, None)
    return dict(status=status, **record)
