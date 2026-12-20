#!/usr/bin/env python3
"""Run the local alternating cap/success HTTP experiment, with no server changes."""
import argparse
from functools import lru_cache
import gzip
import io
import json
import os
from pathlib import Path
import platform
import subprocess
from tempfile import TemporaryDirectory
from time import perf_counter_ns as now
from unittest.mock import patch

from audit_pack import encoded, require
from prepare import digest
import http_drain
from http_recycle_wire import Meter
from run import canonical, check_body
from worker import Worker, session


ARMS = ("abort", "drain-recycle", "drain-reuse")
PAIRS = 8
N = 12_288
CAPPED = 256 << 10
REFERENCE = 2 << 20
SMALL_TAIL = 2048
LIMITS = dict(cache_mb=16, memory_mb=64, max_rows=100_000, timeout=5, grace=1,
              startup_timeout=10, expected_triples=N)
QUERIES = {
    "scan": b"SELECT ?s ?o WHERE { ?s <urn:p> ?o } ORDER BY ?s",
    "short": b"SELECT ?s ?o WHERE { ?s <urn:p> ?o } ORDER BY ?s LIMIT 4096",
    "tiny": b"SELECT ?s ?o WHERE { ?s <urn:p> ?o } ORDER BY ?s LIMIT 64",
    "sentinel": b"SELECT ?o WHERE { <urn:s00000> <urn:p> ?o }",
}


def graph():
    return "".join(f"<urn:s{i:05}> <urn:p> <urn:o{i:05}> .\n" for i in range(N)).encode()


@lru_cache
def reference(name):
    """Specify the ordered fixture directly from its RDF terms, independently of the server."""
    names = ["o"] if name == "sentinel" else ["s", "o"]
    rows = {"sentinel": 1, "tiny": 64, "short": 4096, "scan": N}[name]
    bindings = [{k: dict(type="uri", value=f"urn:{k}{i:05}") for k in names} for i in range(rows)]
    doc = dict(head=dict(vars=names), results=dict(bindings=bindings))
    body = json.dumps(doc, separators=(",", ":")).encode()
    return body, canonical(body, False)


def settings():
    cases = {}
    for name, query in QUERIES.items():
        body, typed = reference(name)
        cases[name] = dict(query_sha256=digest(query), query_bytes=len(query), typed=typed,
                           ordered_bytes=len(body), ordered_sha256=digest(body))
    return dict(protocol="http-alternation-v1", graph_sha256=digest(graph()), cases=cases, pairs=PAIRS,
                max_bytes=CAPPED, validation_bytes=REFERENCE, fault_discard_bytes=SMALL_TAIL,
                limits=LIMITS, drain=http_drain.policy(), rayon_threads=1)


def schedule():
    for block in range(len(ARMS)):
        order = ARMS[block:] + ARMS[:block]
        for arm in order + order[::-1]:
            yield block, arm


class Timed(Worker):
    """Time process transitions outside the existing per-request clock."""

    start_ns = 0
    stop_ns = 0

    def start(self):
        began = now()
        super().start()
        self.start_ns += now() - began

    def stop(self, reason="complete"):
        if self.proc is None:
            return super().stop(reason)
        began = now()
        result = super().stop(reason)
        self.stop_ns += now() - began
        return result


def attempt(worker, arm, case):
    initial, final = worker.start_ns, worker.stop_ns
    begin = now()
    row, body = worker.ask(QUERIES[case])
    retire = arm == "drain-recycle" and row.get("drain", {}).get("reason") == "complete"
    if retire:
        worker.stop("oversized_bytes")
    finished = now()
    if body is not None:
        variables = {"o"} if case == "sentinel" else {"s", "o"}
        row.update(check_body(body, variables, LIMITS["max_rows"], None), bytes=len(body))
    row.update(case=case, forced_recycle=retire, supervised_ns=finished - begin, check_ns=now() - finished,
               start_ns=worker.start_ns - initial, stop_ns=worker.stop_ns - final)
    return row


def run_worker(binary, store, arm, cap=CAPPED):
    args = argparse.Namespace(**LIMITS, store=store, max_bytes=cap, http_drain=arm in ARMS[1:])
    return session("http", binary, args, worker_type=Timed)


def timed(binary, store, block, arm):
    begin = now()
    with run_worker(binary, store, arm) as server:
        rows = [attempt(server, arm, case) for _ in range(PAIRS) for case in ("scan", "sentinel")]
        stopped = server.stop_ns
    return dict(block=block, arm=arm, batch_ns=now() - begin, final_stop_ns=server.stop_ns - stopped, rows=rows)


def audit_schedule():
    # Probe the two framing regimes, including a deliberate discard refusal.
    for case in ("tiny", "short", "scan"):
        cap = 1024 if case == "tiny" else CAPPED
        yield case, "reference", REFERENCE, http_drain.LIMIT
        for arm in ARMS:
            yield case, arm, cap, http_drain.LIMIT
        yield case, "drain-reuse", cap, SMALL_TAIL


def audit(binary, store, case, arm, cap, tail):
    rows = []
    with run_worker(binary, store, arm, cap) as server, patch.object(http_drain, "LIMIT", tail):
        for name in (case, "sentinel"):
            # Readiness traffic is deliberately outside the socket tap.
            if server.proc is None:
                server.start()
            meter = Meter()
            with meter.capture():
                row = attempt(server, arm, name)
            rows.append(dict(sample=row, transfer=meter.record()))
    return dict(arm=arm, cap=cap, tail=tail, rows=rows)


def capture(binary):
    os.environ["RAYON_NUM_THREADS"] = "1"
    config = settings()
    reference.cache_clear()
    before = digest(binary.read_bytes())
    with TemporaryDirectory() as scratch:
        source = Path(scratch) / "data.nt"
        store = Path(scratch) / "store"
        source.write_bytes(graph())
        subprocess.run([binary, "build-disk", source, store, "--build-external"], timeout=60,
                       capture_output=True, check=True)
        # Keep streaming digest and socket instrumentation out of all timed blocks.
        trials = [timed(binary, store, *pair) for pair in schedule()]
        transfers = [audit(binary, store, *params) for params in audit_schedule()]
    require(before == digest(binary.read_bytes()), "server changed")
    return dict(settings=config, binary_sha256=before, system=platform.system(), architecture=platform.machine(),
                python=platform.python_version(), socket_buffer_bytes=io.DEFAULT_BUFFER_SIZE,
                trials=trials, transfers=transfers)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("binary", type=Path)
    p.add_argument("ledger", type=Path)
    args = p.parse_args()
    require(not args.ledger.exists(), "choose a new ledger")
    data = capture(args.binary.resolve())
    with args.ledger.open("xb") as stream:
        stream.write(gzip.compress(encoded(data), mtime=0))


if __name__ == "__main__":
    main()
