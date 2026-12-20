"""Optional HTTP byte-cap recovery. No discarded response can become a typed answer."""
import io
import signal
import time

from framed import blocks

LIMIT = 32 << 20
TIMEOUT_NS = 500_000_000


def policy():
    return dict(version=1, max_discard_bytes=LIMIT, max_discard_ns=TIMEOUT_NS)


class Drain:
    """One request. Discard only after the normal reader would have rejected a declared frame."""

    def __init__(self):
        self.crossing = None
        self.cutoff = None
        self.discarded = 0

    def read(self, response, cap):
        with io.BytesIO() as prefix:
            def crossing():
                self.crossing = time.perf_counter_ns()
                prefix.close()
                # Keep the worker's existing alarm and handler. Never start
                # another full query timeout or give the socket a new grace.
                remaining, _ = signal.getitimer(signal.ITIMER_REAL)
                if remaining <= 0:
                    raise TimeoutError
                self.cutoff = self.crossing + min(TIMEOUT_NS, int(remaining * 1e9))
                if remaining > TIMEOUT_NS / 1e9:
                    signal.setitimer(signal.ITIMER_REAL, TIMEOUT_NS / 1e9)
                return LIMIT

            for chunk in blocks(response, cap, overflow=crossing):
                if self.crossing is None:
                    prefix.write(chunk)
                else:
                    self.discarded += len(chunk)
            return prefix.getvalue() if self.crossing is None else None

    def finish(self, result, started, finished, process):
        if self.crossing is None:
            return
        # A failed drain can only change the worker disposition. The
        # original answer failed the byte cap before the drain started.
        if result["status"] == "client_timeout" or self.cutoff is None or finished > self.cutoff:
            reason = "deadline"
        elif result["status"] == "transport_error":
            reason = "framing_or_transfer"
        elif result.get("aborted"):
            reason = "byte_limit"
        elif process.poll() is not None:
            reason = "worker_exit"
        else:
            reason = "complete"
        result.update(status="oversized_bytes", aborted=reason != "complete",
                      drain=dict(reason=reason, cap_wall_ns=self.crossing - started,
                                 discard_ns=finished - self.crossing, payload_bytes=self.discarded))
