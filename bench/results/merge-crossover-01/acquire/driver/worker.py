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

from framed import Oversized, read


def check_count(body, expected):
    """Require the one typed COUNT binding from this worker, without echoing its body."""
    def unique(pairs):
        obj = dict(pairs)
        if len(obj) != len(pairs):
            raise ValueError
        return obj

    cell = dict(type="literal", value=str(expected), datatype="http://www.w3.org/2001/XMLSchema#integer")
    try:
        answer = json.loads(body, object_pairs_hook=unique)
    except (ValueError, TypeError, RecursionError):
        raise RuntimeError("invalid HTTP startup count") from None
    if answer != {"head": {"vars": ["n"]}, "results": {"bindings": [{"n": cell}]}}:
        raise RuntimeError("wrong or malformed HTTP startup count")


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


def post(port, query, cap, timeout, drain=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
    try:
        headers = {"Accept": "application/sparql-results+json",
                   "Content-Type": "application/sparql-query", "Connection": "close"}
        started = time.perf_counter_ns()
        conn.request("POST", "/sparql", query, headers)
        with conn.getresponse() as response:
            if drain is not None and response.status == 200 and (
                    response.headers.get_content_type() == "application/sparql-results+json"):
                body = drain.read(response, cap)
                if body is None:
                    return {"status": "oversized_bytes"}, None
            else:
                body = read(response, cap)
            elapsed = time.perf_counter_ns() - started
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
    row_key = "id_rows" if mode == "ids" else f"{mode}_rows"
    if status != "ok":
        if mode in {"ids", "owned"} and status in {"oversized_bytes", "oversized_rows"}:
            result[row_key] = rows
        return result, None
    body = proc.stdout.read(size)
    if len(body) != size:
        raise EOFError
    result[row_key] = rows
    return result, body


ANCHOR_POLICIES = ("early", "resume", "frontier")
DISJOINT_POLICIES = ("1", "loop", "loop-guards")
MERGE_SIP_POLICIES = ("off", "fence")
CRJ_MODIFIERS = {"support": ("scalar", "bits"), "bridge": ("scalar", "bits"),
                 "closed": ("domain", "vertices", "components", "count")}
SUBSET_CONTROLS = {"crj_select": ("bound",), "path_factor": ("bag", "point", "tail", "both"),
                   "memory_chain": ("paid-pivots",)}
MODIFIER_FIELDS = {**{k: "crj_" + k for k in CRJ_MODIFIERS}, **{k: k for k in SUBSET_CONTROLS}}
PHYSICAL_AXES = {
    "chain": ("off", "replay", "weighted", "masked", "layered", "closed-fifo", "closed-layered",
              "paid-fifo", "paid-heads", "paid-returns", "paid-pivots", "paid-terminal"),
    "product": ("anchors", "off"),
    "sip": ("auto", "stream", "bitmap", "off"),
}


def physical_options(parser):
    # The full, subset and thermal collectors register every switch
    # explicitly. The shared layout and SP2 experiments already set a
    # closed process environment with their own registered controls.
    parser.set_defaults(isolate_policies=True)
    for axis, modes in PHYSICAL_AXES.items():
        parser.add_argument("--" + axis, choices=modes, help=f"explicit {axis} physical policy")


def check_chain(request, policy):
    """An opted-in budget can execute only the explicitly requested chain."""
    if request is not None and (request not in SUBSET_CONTROLS["memory_chain"] or policy != request):
        raise ValueError("--memory-chain paid-pivots requires --chain paid-pivots")


def physical_controls(args):
    """Only explicitly selected physical axes, in canonical wire order."""
    controls = {}
    for axis, modes in PHYSICAL_AXES.items():
        value = getattr(args, axis, None)
        if value is not None:
            if value not in modes:
                raise ValueError(f"unsupported {axis} control")
            controls[axis] = value
    check_chain(getattr(args, "memory_chain", None), controls.get("chain"))
    return controls


def merge_sip(args):
    """Native PSO merge request, independent of the TL_PHYSICAL sip axis."""
    policy = getattr(args, "merge_sip", None)
    if policy is not None and policy not in MERGE_SIP_POLICIES:
        raise ValueError("unsupported merge SIP control")
    return policy


def worker_env(args, environment=None):
    """Use explicit overrides and respect the caller's control protocol."""
    reserved = ("TRIPLELIGHT_", "TL_CRJ", "TL_REPR_", "TL_MEMORY_", "TL_FACTOR_")
    if merge_sip(args) is not None or getattr(args, "isolate_policies", False) or getattr(args, "trace_merge_sip", False):
        reserved = ("TRIPLELIGHT_", "TL_")
    elif environment is not None:
        # Legacy controllers supply their own complete, registered environment.
        return dict(environment)
    source = os.environ if environment is None else environment
    env = {k: v for k, v in source.items() if k != "TL_PHYSICAL" and not k.startswith(reserved)}
    if getattr(args, "trace_merge_sip", False):
        if merge_sip(args) is None:
            raise ValueError("merge SIP observation requires an explicit merge SIP control")
        env["TRIPLELIGHT_TRACE_MERGE_SIP"] = "1"
    physical = physical_controls(args)
    if physical:
        env["TL_PHYSICAL"] = ",".join(f"{key}={value}" for key, value in physical.items())
    for field, variable, allowed in (
        ("repr_intersect", "TL_REPR_INTERSECT", ("cursor", "packed", "auto", "adaptive", "calibrated", "cardinality")),
        ("factor_count", "TL_FACTOR_COUNT", ("off", "rows", "factor", "auto")),
        ("factor_lifetime", "TL_FACTOR_LIFETIME", ("tracked",)),
        ("factor_roots", "TL_FACTOR_ROOTS", ("stats", "directory")),
        ("sweep", "TL_CRJ_SWEEP", ("row", "column", "auto")),
        ("crj_select", "TL_CRJ_SELECT", SUBSET_CONTROLS["crj_select"]),
        ("path_factor", "TL_FACTOR_PATH", SUBSET_CONTROLS["path_factor"]),
        ("memory_chain", "TL_MEMORY_CHAIN", SUBSET_CONTROLS["memory_chain"]),
        ("anchor", "TL_CRJ_ANCHOR", ANCHOR_POLICIES),
    ):
        value = getattr(args, field, None)
        if value is not None:
            if value not in allowed:
                raise ValueError(f"unsupported {field} control")
            env[variable] = value
    if getattr(args, "trace_plan", False):
        env["TRIPLELIGHT_TRACE_PLAN"] = "1"
    for field, variable in (("memory_log", "TL_MEMORY_LOG"), ("repr_log", "TL_REPR_LOG")):
        if getattr(args, field, None):
            env[variable] = str(getattr(args, field))
    force = getattr(args, "memory_spill_rows", None)
    if force is not None:
        if "TL_MEMORY_LOG" not in env or type(force) is not int or force < 0:
            raise ValueError("a forced spill needs a diagnostic log and a nonnegative row count")
        env["TL_MEMORY_SPILL_ROWS"] = str(force)
    if getattr(args, "disjoint", None):
        env["TL_CRJ_DISJOINT"] = args.disjoint
    if not getattr(args, "crj", None):
        return env
    env["TL_CRJ"] = args.crj
    if getattr(args, "frame", None):
        env["TL_CRJ_FRAME"] = args.frame
        if getattr(args, "frontier", None):
            env["TL_CRJ_FRONTIER"] = args.frontier
        if getattr(args, "frame_order", False):
            env["TL_CRJ_FRAME_ORDER"] = "1"
    for control in ("support", "closed", "bridge", "domain", "open"):
        if getattr(args, control, None):
            key = "TL_CRJ_" + control.upper()
            env[key] = getattr(args, control)
            if getattr(args, control + "_path", None):
                env[key + "_LOG"] = str(getattr(args, control + "_path"))
    if getattr(args, "diagonal", None):
        env["TL_CRJ_DIAGONAL"] = args.diagonal
    if getattr(args, "dispatch_path", None):
        env["TL_CRJ_LOG"] = str(args.dispatch_path)
    if getattr(args, "trace_path", None):
        env["TL_CRJ_TRACE"] = str(args.trace_path)
    if getattr(args, "factor_path", None):
        env["TL_CRJ_FACTOR_LOG"] = str(args.factor_path)
    if getattr(args, "factor", None):
        env["TL_CRJ_FACTOR"] = args.factor
        if "TL_CRJ_TRACE" in env and getattr(args, "trace_factor_path", None):
            env["TL_CRJ_TRACE_FACTORS"] = str(args.trace_factor_path)
        if getattr(args, "strip", None) is not None:
            if type(args.strip) is not int or args.strip < 2:
                raise ValueError("a strip needs at least two cursor slots")
            env["TL_CRJ_STRIP"] = str(args.strip)
            if getattr(args, "strip_retire", False):
                env["TL_CRJ_STRIP_RETIRE"] = "1"
    return env


class Worker:
    def __init__(self, mode, binary, args, scratch):
        self.mode = mode
        self.binary = binary
        self.args = args
        self.scratch = scratch
        self.proc = None
        self.leaf = self.spill = self.ready = None
        self.starts = 0
        self.wall_limit = args.timeout + args.grace

    def pipe_command(self):
        args = self.args
        protocol = ["owned-v1"] if self.mode == "owned" else []
        return [self.binary, *protocol, args.store, str(args.cache_mb), str(args.timeout),
                str(args.memory_mb), str(args.max_rows), str(args.max_bytes)]

    def start(self, *, environment=None, stderr=subprocess.DEVNULL):
        args = self.args
        env = worker_env(args, environment)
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
        if policy := merge_sip(args):
            if self.mode not in ("http", "ids", "owned"):
                raise ValueError("merge SIP requires a native worker")
            command.append(f"--merge-sip={policy}")
        self.starts += 1
        if getattr(args, "cgroup", None):
            self.leaf = args.cgroup.create()
        try:
            if self.leaf:
                self.spill = tempfile.TemporaryDirectory(dir=self.scratch)
                env["TRIPLELIGHT_SCRATCH_DIR"] = self.spill.name
                command = self.leaf.command(command)
            self.proc = subprocess.Popen(command, stdin=stream, stdout=stream, stderr=stderr, env=env)
            self.await_ready()
            if self.leaf:
                self.ready = self.leaf.snapshot(self.proc)
        except Exception as exc:
            if self.leaf:
                timed_out = isinstance(exc, (TimeoutError, DeadlineExceeded))
                reason = self.stop("startup_timeout" if timed_out else "startup_failure")
                raise RuntimeError(f"{self.mode} {reason}") from exc
            raise

    def await_ready(self):
        with deadline(self.args.startup_timeout):
            if self.mode == "http":
                self.http_count()
            elif self.proc.stdout.readline(128) != f"ready {self.args.expected_triples}\n".encode("ascii"):
                raise RuntimeError(f"{self.mode} worker failed startup verification")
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
        if record["status"] == "timeout":
            raise TimeoutError("HTTP startup count timed out")
        if record["status"] != "ok":
            raise RuntimeError("HTTP startup count failed")
        check_count(body, self.args.expected_triples)

    def stop(self, reason="complete"):
        proc, self.proc = self.proc, None
        if proc is not None:
            self.reap(proc)
        if self.leaf:
            leaf, self.leaf = self.leaf, None
            try:
                final = leaf.close()
                if final["oom_kill"]:
                    reason = "worker_oom" if self.ready else "startup_oom"
                segment = dict(mode=self.mode, start=self.starts, reason=reason,
                               worker_exit=proc.returncode if proc else None,
                               controls=leaf.controls, ready=self.ready, final=final)
                with (self.args.output / "cgroups.jsonl").open("a") as out:
                    print(json.dumps(segment, separators=(",", ":")), file=out)
            finally:
                self.ready = None
                if self.spill:
                    self.spill.cleanup()
                    self.spill = None
        return reason

    @staticmethod
    def reap(proc):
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
        if self.leaf and self.proc.poll() is not None:
            self.stop("exited_between_requests")
        if self.proc is None:
            self.start()
        drain = None
        if self.mode == "http" and getattr(self.args, "http_drain", False):
            from http_drain import Drain
            drain = Drain()
        before = self.leaf.snapshot(self.proc) if self.leaf else None
        started = time.perf_counter_ns()
        try:
            with deadline(self.wall_limit):
                if self.mode == "http":
                    result, body = post(self.port, query, self.args.max_bytes, self.wall_limit, drain)
                else:
                    result, body = embedded(self.proc, query, self.args.max_bytes, self.mode)
        except (DeadlineExceeded, TimeoutError):
            result, body = {"status": "client_timeout", "aborted": True}, None
        except Oversized:
            result, body = {"status": "oversized_bytes", "aborted": True}, None
        except (OSError, ValueError, EOFError, http.client.HTTPException):
            result, body = {"status": "transport_error", "aborted": True}, None
        finished = time.perf_counter_ns()
        if drain is not None:
            drain.finish(result, started, finished, self.proc)
        result.update(wall_ns=finished - started, start=self.starts)
        if self.leaf:
            after = self.leaf.snapshot(None if result.get("aborted") else self.proc)
            result["cgroup"] = self.leaf.change(before, after)
            if "drain" in result and after.get("oom", 0):
                result.update(aborted=True)
                result["drain"]["reason"] = "memory_pressure"
            if after["oom_kill"]:
                result.update(status="worker_oom", aborted=True)
                body = None
        if result.get("aborted"):
            # Aborted reads may leave work in flight. Recheck OOM counters after reap.
            result["worker_exit"] = self.proc.poll()
            result["status"] = self.stop(result["status"])
            if "drain" in result and result["status"] == "worker_oom":
                result["drain"]["reason"] = "worker_oom"
        return result, body


@contextmanager
def session(mode, binary, args, worker_type=Worker):
    with tempfile.TemporaryDirectory(prefix="wdbench-") as scratch:
        worker = worker_type(mode, binary, args, scratch)
        try:
            yield worker
        except BaseException:
            worker.stop("interrupted")
            raise
        else:
            worker.stop()
