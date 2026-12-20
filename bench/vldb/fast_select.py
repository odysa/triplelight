"""Optional, untimed typed verification of a complete response or a captured file."""
from contextlib import nullcontext
import io
import os
from pathlib import Path
import re
import subprocess
import tempfile

import verify_select


def verify(source, ordered, *, binary, max_rows=16_000_000, max_bytes=4 << 30, scratch_bytes=2 << 30):
    """Restrict the fast path to the shape proved by the child. Replay anything else."""
    budgets = (max_rows, max_bytes, scratch_bytes)
    if type(ordered) is not bool or any(type(n) is not int or not 1 <= n < 2**63 for n in budgets):
        raise ValueError("expected a Boolean order flag and positive signed 64-bit budgets")
    data = source if isinstance(source, bytes) else None
    with (nullcontext(None) if data is not None else Path(source).open("rb")) as stream:
        size = len(data) if data is not None else os.fstat(stream.fileno()).st_size
        if size > max_bytes:
            raise verify_select.Rejected("oversized_bytes")
        # Close and clean up the fast runs before invoking a generic merge.
        with tempfile.TemporaryDirectory(prefix="iri-") as scratch:
            cmd = [binary, scratch, "ordered" if ordered else "bag", *map(str, budgets)]
            # The response is a tiny fixed frame. A separate output descriptor
            # lets subprocess write a resident body with one blocking write
            # instead of multiplexing PIPE_BUF-sized chunks in Python.
            with tempfile.TemporaryFile(dir=scratch) as reply:
                proc = subprocess.run(cmd, stdin=stream, input=data, stdout=reply)
                reply.seek(0)
                frame = reply.read(256)
        if proc.returncode == 3 and not frame:
            if stream is not None:
                stream.seek(0)
            try:
                answer = verify_select.verify(stream if stream is not None else io.BytesIO(data),
                                              ordered=ordered, max_rows=max_rows, max_bytes=max_bytes,
                                              scratch_bytes=scratch_bytes)
            except (ValueError, RecursionError) as exc:
                raise verify_select.Rejected("invalid_answer") from exc
            if answer["bytes"] != size:
                raise OSError("captured file size changed")
            return dict(answer, backend="verify_select")
    if proc.returncode == 2 and frame in (b"oversized_bytes\n", b"oversized_rows\n"):
        raise verify_select.Rejected(frame.decode().strip())
    match = re.fullmatch(rb"([0-9]{1,19}) ([a-f0-9]{64}) ([0-9]{1,19}) ([a-f0-9]{64}) ([0-9]{1,19})\n", frame)
    if proc.returncode or not match:
        raise OSError("IRI verifier failed")
    rows, typed, count, wire, peak = match.groups()
    if int(count) != size or int(rows) > max_rows or int(peak) > scratch_bytes:
        raise OSError("inconsistent verifier receipt")
    return dict(typed=[int(rows), typed.decode()], bytes=size, wire_sha256=wire.decode(),
                ordered=ordered, spill_bytes_peak=int(peak), backend="iri-verify-v1")


def canonical(source, ordered, **options):
    """Return the same [count, SHA-256] as run_queries.canonical for supported answers."""
    return verify(source, ordered, **options)["typed"]
