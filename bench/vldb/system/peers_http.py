"""Loopback transport shared by all six fixture servers."""
from contextlib import closing
import gzip
import http.client
from pathlib import Path
import sys
import time
from urllib.parse import urlencode

from peers import BODY_LIMIT, PROBE, REQUEST_SECONDS, bag, classify, digest, require
from blocks import clear_cache
from wdbench.framed import Oversized, read

sys.path.insert(1, str(Path(__file__).resolve().parents[1] / "wdbench"))
from worker import DeadlineExceeded, deadline

JSON_TYPES = {"application/sparql-results+json", "application/json"}


def questions(root, graph):
    require(digest((root / "graph.nt").read_bytes()) == graph["graph_sha256"], "fixture file drift")
    queries = []
    for spec in graph["cases"]:
        query = PROBE if spec["id"] == "graph" else (root / "queries" / (spec["id"] + ".rq")).read_bytes()
        require(digest(query) == spec["query_sha256"], "fixture request drift")
        queries.append((spec, urlencode({"query": query}).encode("ascii")))
    return queries


def exchange(target, payload, clear, *, send_close=True):
    """Fully drain into a bounded buffer. The counter excludes cache invalidation and parsing."""
    require(target.scheme == "http" and target.hostname == "127.0.0.1" and target.port, "loopback only")
    state = None
    if clear:
        try:
            with deadline(REQUEST_SECONDS):
                state = clear_cache(target)
        except (DeadlineExceeded, OSError, ValueError, http.client.HTTPException, RuntimeError):
            return dict(status="cache_error"), None
    options = {"Accept": "application/sparql-results+json",
               "Content-Type": "application/x-www-form-urlencoded", "Connection": "close"}
    # Some servers send a close-delimited response if asked to close. Let
    # them frame the body explicitly. The client still closes each socket.
    if not send_close:
        del options["Connection"]
    path = target.path + ("?" + target.query if target.query else "")
    metrics = dict(cache=state)
    with closing(http.client.HTTPConnection(target.hostname, target.port, timeout=REQUEST_SECONDS)) as conn:
        start = time.perf_counter_ns()
        try:
            with deadline(REQUEST_SECONDS):
                start = time.perf_counter_ns()
                conn.request("POST", path, payload, options)
                with conn.getresponse() as response:
                    metrics["code"] = response.status
                    body = read(response, BODY_LIMIT)
                    metrics["ns"] = time.perf_counter_ns() - start
                    media = response.headers.get_content_type()
                    if response.status != 200:
                        status = "http_error"
                    elif media not in JSON_TYPES:
                        status = "wrong_mime"
                    else:
                        status = "complete"
                    return dict(metrics, status=status, bytes=len(body), wire_sha256=digest(body)), body
        except (DeadlineExceeded, TimeoutError):
            reason = "timeout"
        except Oversized:
            reason = "oversized"
        except (OSError, ValueError, EOFError, http.client.HTTPException):
            reason = "transport_error"
    return dict(metrics, status=reason, ns=time.perf_counter_ns() - start), None


def verify(body, spec, qlever, *, virtuoso=False):
    try:
        return classify(spec, bag(body, qlever=qlever, virtuoso=virtuoso))
    except (KeyError, TypeError, ValueError, RecursionError):
        return dict(status="invalid_answer")


class Capture:
    """Archive every distinct full response. Keep arbitrary error content private."""
    def __init__(self, root):
        self.root = root
        self.verified = {}
        for folder in ("answers", "errors"):
            (root / folder).mkdir()

    def ask(self, target, arm, spec, payload):
        clear = arm == "qlever"
        record, body = exchange(target, payload, clear, send_close=False)
        if body is None:
            return record
        wire = record["wire_sha256"]
        if record["status"] == "complete":
            key = spec["query_sha256"], wire, arm, spec["typed"][1]
            if key not in self.verified:
                self.verified[key] = verify(body, spec, clear, virtuoso=arm == "virtuoso")
            record.update(self.verified[key])
        folder = "answers" if "typed" in record else "errors"
        dest = self.root / folder / (wire + ".gz")
        if not dest.exists():
            with dest.open("xb") as stream:
                with gzip.GzipFile(fileobj=stream, filename="", mode="wb", mtime=0) as compressed:
                    compressed.write(body)
        return record
