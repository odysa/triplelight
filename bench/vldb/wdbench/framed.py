"""Bounded body reads for TripleLight's two explicit HTTP response formats."""
import io
import re


class Oversized(Exception):
    pass


def blocks(response, cap, *, overflow=None):
    # HTTPResponse.read() accepts EOF inside the zero chunk and silently
    # discards two arbitrary bytes as a chunk separator. Use its buffered
    # input after header parsing and require the frames tiny_http sends.
    source = response.fp
    lengths = response.headers.get_all("Content-Length", [])
    transfer = response.headers.get_all("Transfer-Encoding", [])
    if response.headers.get("Content-Encoding") or response.headers.defects:
        raise ValueError
    if transfer:
        if lengths or len(transfer) != 1 or transfer[0].lower() != "chunked":
            raise ValueError
    elif len(lengths) != 1 or not re.fullmatch("[0-9]{1,19}", lengths[0]):
        raise ValueError
    while True:
        if transfer:
            line = source.readline(20)
            if not re.fullmatch(rb"[0-9a-fA-F]{1,16}\r\n", line):
                raise EOFError
            size = int(line, 16)
            if not size:
                if source.read(2) != b"\r\n":
                    raise EOFError
                return
        else:
            size = int(lengths[0])
        if size > cap:
            # The callback may switch to a single bounded discard budget.
            # Enter it before reading any payload in the crossing frame.
            if overflow is None:
                raise Oversized
            cap, overflow = overflow(), None
            if size > cap:
                raise Oversized
        cap -= size
        while size:
            part = source.read(min(size, 256 << 10))
            if not part:
                raise EOFError
            size -= len(part)
            yield part
        if not transfer:
            return
        if source.read(2) != b"\r\n":
            raise EOFError


def read(response, cap):
    # A list of tiny frame objects could exhaust memory below the byte cap.
    out = io.BytesIO()
    for part in blocks(response, cap):
        out.write(part)
    return out.getvalue()
