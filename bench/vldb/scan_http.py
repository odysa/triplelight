#!/usr/bin/env python3
"""Measure HTTP first body byte, drained scans and stalled readers on LUBM100.

Run a reduced generated fixture with --smoke. See scan_http.md for timing,
validation and memory scope, especially before enabling --large-drains.
"""
import argparse
from contextlib import contextmanager
import hashlib
import http.client
import json
import os
from pathlib import Path
import platform
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
from urllib.parse import urlencode

from http_cost import drain, linux_peak, ready, server_usage, stop
from modes import sha256
from run_queries import canonical
from scan_oracle import EXPECTED, SOURCE, STUDENT, TYPE

Q14 = Path(__file__).resolve().parents[1] / "lubm" / "q14.rq"
Q14_ANSWER = [795970, "dc05cbd8def83967cc7132829f4560f5c84f4476636b8a39fd54947d483cdbe1"]
QUERIES = {"q14": Q14.read_text(), "types": "SELECT ?s ?o { ?s a ?o }", "all": "SELECT ?s ?p ?o { ?s ?p ?o }"}
SMOKE_ROWS = 10_003


def fixture(binary, root, orders):
    source = root / "students.nt"
    base = root / "base"
    types, names, students = [], [], []
    uri = TYPE[1:-1].decode()
    student = STUDENT[1:-1].decode()
    with source.open("w") as out:
        for i in range(SMOKE_ROWS):
            s = f"urn:student:{i}"
            out.write(f'<{s}> <{uri}> <{student}> .\n<{s}> <urn:name> "Student {i}" .\n')
            subject = {"type": "uri", "value": s}
            students.append({"X": subject})
            types.append({"s": subject, "o": {"type": "uri", "value": student}})
            names.append({"s": subject, "p": {"type": "uri", "value": "urn:name"},
                          "o": {"type": "literal", "value": f"Student {i}"}})
    subprocess.run([binary, "build-disk", source, base, f"--orders={orders}", "--parallel-load=1"], check=True)
    triples = names + [dict(row, p={"type": "uri", "value": uri}) for row in types]
    expected = {}
    for name, rows in (("q14", students), ("types", types), ("all", triples)):
        expected[name] = canonical(json.dumps({"head": {"vars": list(rows[0])}, "results": {"bindings": rows}}), False)
    return base, expected


@contextmanager
def server(binary, store, env):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    proc = subprocess.Popen([binary, "serve", store, str(port), "--disk", "--cache-mb=6144", "--no-stats"],
                            env=env, stdout=subprocess.DEVNULL)
    try:
        ready(proc, port)
        yield proc, port
    finally:
        if proc.returncode is None:
            proc.kill()
            proc.wait()


def resident_kib(pid):
    if sys.platform.startswith("linux"):
        for line in Path(f"/proc/{pid}/status").read_text().splitlines():
            if line.startswith("VmRSS:") and line.endswith(" kB"):
                return int(line.split()[1])
        raise RuntimeError("missing Linux VmRSS")
    return int(subprocess.check_output(["ps", "-o", "rss=", "-p", str(pid)]))


def request(query):
    return urlencode({"query": query}).encode()


def full(response, prefix):
    """Hash in 1 MiB requests. Retain a three-byte suffix for the final delimiter check."""
    digest = hashlib.sha256(prefix)
    size = len(prefix)
    tail = prefix[-3:]
    while chunk := response.read(1 << 20):
        digest.update(chunk)
        size += len(chunk)
        tail = chunk[-3:] if len(chunk) >= 3 else (tail + chunk)[-3:]
    if tail != b"]}}":
        raise RuntimeError("truncated SPARQL JSON")
    return dict(bytes=size, wire_sha256=digest.hexdigest())


def sample(port, pid, payload, prefix, hold_ms=0):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=180)
    headers = {"Accept": "application/sparql-results+json", "Connection": "close",
               "Content-Type": "application/x-www-form-urlencoded"}
    try:
        start = time.perf_counter_ns()
        conn.connect()
        if hold_ms:
            conn.sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4096)
        conn.request("POST", "/sparql", payload, headers)
        with conn.getresponse() as response:
            if response.status != 200:
                raise RuntimeError(f"HTTP {response.status}")
            first = response.read(1)
            row = dict(first_body_ms=(time.perf_counter_ns() - start) / 1e6)
            if first + response.read(len(prefix) - 1) != prefix:
                raise RuntimeError("first 64 rows differ from the checked LIMIT answer")
            if hold_ms:
                time.sleep(hold_ms / 1000)
                row.update(stalled_rss_kib=resident_kib(pid), stalled_peak_kib=linux_peak(pid))
            else:
                row.update(full(response, prefix), drain_ms=(time.perf_counter_ns() - start) / 1e6)
    finally:
        conn.close()
    if hold_ms:
        elapsed, body = drain(port, request("ASK { ?s ?p ?o }"))
        if json.loads(body).get("boolean") is not True:
            raise RuntimeError("service probe failed after disconnect")
        row["next_ask_ms"] = elapsed
    return row


def compare(bins, store, env, name, smoke_answers, order, warm, hold_ms, complete):
    query = QUERIES[name]
    payload = request(query)
    # Prime an independent reference process. LIMIT follows the ordinary
    # first-match plan, returning an independently framed short result.
    with server(bins["A"], store, env) as (proc, port):
        _, short = drain(port, request(query + "\nLIMIT 64"))
        prefix = short.removesuffix(b"]}}")
        check = canonical(short, True)
        if check[0] != 64 or prefix == short:
            raise RuntimeError("invalid LIMIT reference")
        ref = dict(query_sha256=hashlib.sha256(query.encode()).hexdigest(), first_64_ordered=check,
                   prefix_bytes=len(prefix), prefix_sha256=hashlib.sha256(prefix).hexdigest())
        if complete:
            if smoke_answers or name == "q14":
                expected = smoke_answers[name] if smoke_answers else Q14_ANSWER
                _, body = drain(port, payload)
                if canonical(body, False) != expected or not body.startswith(prefix):
                    raise RuntimeError(f"{name} typed reference mismatch")
                ref.update(answer=expected, rows=expected[0], bytes=len(body), wire_sha256=hashlib.sha256(body).hexdigest())
                del body
            else:
                row = sample(port, proc.pid, payload, prefix)
                ref.update(rows=EXPECTED[name][0], bytes=row["bytes"], wire_sha256=row["wire_sha256"])
            if not smoke_answers and (ref["rows"], ref["bytes"], ref["wire_sha256"]) != EXPECTED[name]:
                raise RuntimeError(f"{name} differs from the independent four-order UBA100 oracle")
        stop(proc)

    for phase in (["full", "stall"] if complete else ["stall"]):
        starts = ref[phase] = dict(A=[], B=[])
        for tag in order:
            with server(bins[tag], store, env) as (proc, port):
                if phase == "stall":
                    rows = [sample(port, proc.pid, payload, prefix, hold_ms)]
                else:
                    rows = []
                    for _ in range(1 + warm):
                        row = sample(port, proc.pid, payload, prefix)
                        if any(row[k] != ref[k] for k in ("bytes", "wire_sha256")):
                            raise RuntimeError(f"{name} full body mismatch on {tag}")
                        rows.append(row)
                peak = linux_peak(proc.pid)
                usage = server_usage(stop(proc), len(rows) + int(phase == "stall"), peak)
                starts[tag].append(dict(samples=rows, **usage))
                print(name, phase, tag, f"{rows[0]['first_body_ms']:.3f} ms first body",
                      usage["server_peak_kib"], "KiB peak", flush=True)
    return ref


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("output", type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--lubm", type=Path, help="UBA100 build-disk directory")
    mode.add_argument("--smoke", action="store_true", help="build a temporary 20K-triple fixture")
    parser.add_argument("--smoke-orders", type=int, choices=(4, 6), default=4)
    parser.add_argument("--large-drains", action="store_true", help="also drain the 2- and 3-column scans")
    parser.add_argument("--blocks", type=int, default=1, help="ABBA blocks per phase and query")
    parser.add_argument("--warm", type=int, default=1, help="additional full drains per start")
    parser.add_argument("--hold-ms", type=int, default=250, help="pause after 64 rows before closing the socket")
    args = parser.parse_args()
    if args.blocks < 1 or args.warm < 0 or args.hold_ms < 1:
        parser.error("provide positive blocks and hold duration, and nonnegative warm count")
    bins = {"A": args.baseline.resolve(), "B": args.candidate.resolve()}
    env = dict(os.environ, TRIPLELIGHT_HOST="127.0.0.1")
    with TemporaryDirectory() as temp:
        if args.smoke:
            env["RAYON_NUM_THREADS"] = "1"
            store, expected = fixture(bins["A"], Path(temp), args.smoke_orders)
        else:
            store, expected = args.lubm.resolve(), None
        if not (store / "MANIFEST").is_file() or (store / "CURRENT").exists():
            parser.error("use an immutable build-disk directory")
        if args.output.resolve().is_relative_to(store) or args.output.resolve() in bins.values():
            parser.error("write the report outside the base and binaries")
        boot = Path("/proc/sys/kernel/random/boot_id")
        report = dict(timestamp=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), kernel=platform.release(),
                      platform=sys.platform, boot=boot.read_text().strip() if boot.exists() else None,
                      order="ABBA" * args.blocks, warm=args.warm, hold_ms=args.hold_ms, smoke=args.smoke,
                      rayon_num_threads=env.get("RAYON_NUM_THREADS"), cache_mib=6144, stats=False,
                      binary_sha256={tag: sha256(binary) for tag, binary in bins.items()},
                      manifest_sha256=sha256(store / "MANIFEST"), queries={},
                      smoke_orders=args.smoke_orders if args.smoke else None,
                      reference_source_sha256=None if args.smoke else SOURCE,
                      drain_scope="new connection through final body byte including incremental SHA-256",
                      stall_scope="hold after 64 verified rows, close and probe with a separate ASK",
                      cpu_scope="whole process including startup and all requests, including any ASK")
        for name in QUERIES:
            report["queries"][name] = compare(bins, store, env, name, expected, report["order"], args.warm,
                                               args.hold_ms, name == "q14" or args.large_drains)
        args.output.write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()
