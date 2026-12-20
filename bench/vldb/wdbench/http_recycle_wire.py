"""Untimed, single-client response audit. Leave the actual timing paths untouched."""
import hashlib
import http.client
import io
from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import patch

import framed
import http_drain


class SocketReads(io.RawIOBase):
    """Count socket payload seen by Python, including HTTP headers and read-ahead."""

    def __init__(self, sock, meter):
        super().__init__()
        self.source = sock.makefile("rb", buffering=0)
        self.meter = meter

    def readable(self):
        return True

    def readinto(self, buf):
        count = self.source.readinto(buf)
        if count:
            self.meter.socket_bytes += count
        return count

    def close(self):
        try:
            self.source.close()
        finally:
            super().close()


class Meter:
    """Digest the prefix and discarded tail in wire order without retaining either."""

    def __init__(self):
        self.socket_bytes = self.decoded_bytes = 0
        self.framing = None
        self.complete = False
        self.sha = hashlib.sha256()

    def observe(self, chunks):
        for part in chunks:
            self.decoded_bytes += len(part)
            self.sha.update(part)
            yield part
        self.complete = True

    @contextmanager
    def capture(self):
        # Scope instrumentation to one untimed request after startup. Both
        # readers still use the original parser and the original alarms.
        blocks = framed.blocks
        meter = self

        class Response(http.client.HTTPResponse):
            def __init__(self, sock, *args, **kwargs):
                tap = SimpleNamespace(makefile=lambda mode: io.BufferedReader(SocketReads(sock, meter)))
                super().__init__(tap, *args, **kwargs)

        def count(response, cap, **kwargs):
            self.framing = "chunked" if response.chunked else "length"
            yield from self.observe(blocks(response, cap, **kwargs))

        with (patch.object(http.client.HTTPConnection, "response_class", Response),
              patch.object(framed, "blocks", count), patch.object(http_drain, "blocks", count)):
            yield

    def record(self):
        return dict(socket_bytes=self.socket_bytes, decoded_bytes=self.decoded_bytes, framing=self.framing,
                    complete=self.complete, body_sha256=self.sha.hexdigest())
