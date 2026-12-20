"""Supervise one HTTP or pipe worker. No query or server text goes to a report."""
from contextlib import contextmanager
import http.client
import json
import os
import signal
import socket
import subprocess
import tempfile
import time


class Oversized(Exception):
    pass


class DeadlineExceeded(Exception):
    """Separate from OSError so socket retries cannot swallow the alarm."""


@contextmanager
def deadline(seconds):
    """Bound the entire exchange, including a dribbling body or a blocked pipe."""
    def expired(*_):
        raise DeadlineExceeded

    old = signal.signal(signal.SIGALRM, expired)
    previous = signal.setitimer(signal.ITIMER_REAL, seconds)
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, *previous)
        signal.signal(signal.SIGALRM, old)


def http_status(code, body):
    if code == 503:
        if body == b"query timed out":
            return "timeout"
        if body.startswith(b"query needs more memory than its budget"):
            return "memory_limit"
    return {400: "syntax", 500: "storage_error", 501: "unsupported"}.get(code, "error")


def post(port, query, cap, timeout):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
    try:
        headers = {"Accept": "application/sparql-results+json",
                   "Content-Type": "application/sparql-query", "Connection": "close"}
        started = time.perf_counter_ns()
        conn.request("POST", "/sparql", query, headers)
        response = conn.getresponse()
        if response.length is not None and response.length > cap:
            raise Oversized
        body = response.read(cap + 1)
        elapsed = time.perf_counter_ns() - started
        if len(body) > cap:
            raise Oversized
        # read(n) can return a short body without raising IncompleteRead.
        if response.length:
            raise EOFError
        if response.status != 200:
            return {"status": http_status(response.status, body), "http_status": response.status,
                    "http_ns": elapsed}, None
        if response.headers.get_content_type() != "application/sparql-results+json":
            return {"status": "invalid_answer"}, None
        return {"status": "ok", "http_ns": elapsed}, body
    finally:
        conn.close()


# The helper emits one length-delimited body per successful SELECT. Engine
# errors are fixed identifiers, never exception strings or partial results.
PIPE_STATUSES = {"ok", "timeout", "memory_limit", "unsupported", "syntax", "storage_error",
                 "unexpected_result", "error", "oversized_rows", "oversized_bytes"}


def embedded(proc, query, cap, mode="ids"):
    proc.stdin.write(query + b"\n")
    proc.stdin.flush()
    status, ns, rows, size = proc.stdout.readline(128).decode("ascii").split()
    ns, rows, size = int(ns), int(rows), int(size)
    if (status not in PIPE_STATUSES or min(ns, rows, size) < 0 or size > cap
            or (status == "ok") != (size > 0)):
        raise ValueError
    result = {"status": status, f"{mode}_ns": ns}
    if status != "ok":
        if mode == "ids" and status in {"oversized_bytes", "oversized_rows"}:
            result["id_rows"] = rows
        return result, None
    body = proc.stdout.read(size)
    if len(body) != size:
        raise EOFError
    result["id_rows" if mode == "ids" else f"{mode}_rows"] = rows
    return result, body


class Worker:
    def __init__(self, mode, binary, args, scratch):
        self.mode = mode
        self.binary = binary
        self.args = args
        self.scratch = scratch
        self.proc = None
        self.starts = 0
        self.wall_limit = args.timeout + args.grace

    def pipe_command(self):
        args = self.args
        return [self.binary, args.store, str(args.cache_mb), str(args.timeout),
                str(args.memory_mb), str(args.max_rows), str(args.max_bytes)]

    def start(self):
        args = self.args
        env = {k: v for k, v in os.environ.items() if not k.startswith("TRIPLELIGHT_")}
        env.update(TRIPLELIGHT_HOST="127.0.0.1", TRIPLELIGHT_SCRATCH_DIR=self.scratch)
        if self.mode == "http":
            with socket.socket() as sock:
                sock.bind(("127.0.0.1", 0))
                self.port = sock.getsockname()[1]
            command = [self.binary, "serve", args.store, str(self.port), "--disk", "--no-stats",
                       f"--cache-mb={args.cache_mb}", f"--query-memory-mb={args.memory_mb}",
                       f"--query-timeout={args.timeout}"]
            stream = subprocess.DEVNULL
        else:
            command = self.pipe_command()
            stream = subprocess.PIPE
        self.proc = subprocess.Popen(command, stdin=stream, stdout=stream, stderr=subprocess.DEVNULL, env=env)
        self.starts += 1
        with deadline(args.startup_timeout):
            if self.mode == "http":
                count = self.http_count()
            else:
                fields = self.proc.stdout.readline(128).split()
                if len(fields) != 2 or fields[0] != b"ready" or not fields[1].isdigit():
                    raise RuntimeError(f"{self.mode} worker failed startup verification")
                count = int(fields[1])
            if count != args.expected_triples:
                raise RuntimeError(f"wrong store cardinality ({count})")
            if self.proc.poll() is not None:
                raise RuntimeError("worker exited during startup")

    def http_count(self):
        # Validate the graph size on every fresh process, outside the timer.
        while self.proc.poll() is None:
            try:
                with socket.create_connection(("127.0.0.1", self.port), timeout=1):
                    break
            except OSError:
                time.sleep(0.05)
        else:
            raise RuntimeError("HTTP process did not start")
        record, body = post(self.port, b"SELECT (COUNT(*) AS ?n) WHERE { ?s ?p ?o }", 4096, self.wall_limit)
        if record["status"] != "ok":
            raise RuntimeError("HTTP startup count failed")
        return int(json.loads(body)["results"]["bindings"][0]["n"]["value"])

    def stop(self):
        if self.proc is None:
            return
        proc, self.proc = self.proc, None
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
        for stream in (proc.stdin, proc.stdout):
            if stream:
                try:
                    stream.close()
                except BrokenPipeError:
                    pass

    def ask(self, query):
        if self.proc is None:
            self.start()
        started = time.perf_counter_ns()
        try:
            with deadline(self.wall_limit):
                if self.mode == "http":
                    result, body = post(self.port, query, self.args.max_bytes, self.wall_limit)
                else:
                    result, body = embedded(self.proc, query, self.args.max_bytes, self.mode)
            result.update(wall_ns=time.perf_counter_ns() - started, start=self.starts)
            return result, body
        except (DeadlineExceeded, TimeoutError):
            status = "client_timeout"
        except Oversized:
            status = "oversized_bytes"
        except (OSError, ValueError, EOFError, http.client.HTTPException):
            status = "transport_error"
        elapsed = time.perf_counter_ns() - started
        # Aborted reads may leave work in flight or a partial frame in stdout.
        exited = self.proc.poll()
        self.stop()
        return {"status": status, "wall_ns": elapsed, "start": self.starts,
                "aborted": True, "worker_exit": exited}, None


@contextmanager
def session(mode, binary, args, worker_type=Worker):
    with tempfile.TemporaryDirectory(prefix="wdbench-") as scratch:
        worker = worker_type(mode, binary, args, scratch)
        try:
            yield worker
        finally:
            worker.stop()
