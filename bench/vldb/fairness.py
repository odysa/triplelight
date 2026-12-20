#!/usr/bin/env python3
"""Measure mixed HTTP workloads and stalled readers on the synthetic LUBM store.

Use two release binaries and a bare build-disk base. See fairness.md for
timing boundaries, memory requirements and limitations.
"""
import argparse
from contextlib import contextmanager, ExitStack
import gzip
import hashlib
import http.client
import json
import os
from pathlib import Path
import platform
import resource
import socket
import subprocess
import tempfile
import time
from urllib.parse import urlencode

from http_cost import ANSWERS, drain, linux_peak, ready, server_usage, stop
from modes import sha256
from run_queries import canonical, load_queries

Q14 = "lubm_q14_large_scan"
UB = "PREFIX ub: <http://swat.cse.lehigh.edu/onto/univ-bench.owl#> "
DEPT = "http://www.Department0.University0.edu/"
QUERIES = {
    "q14": dict(load_queries("synthetic:lubm"))[Q14],
    "point": UB + f"SELECT ?advisor WHERE {{ <{DEPT}Student0> ub:advisor ?advisor }}",
    "join": UB + f"SELECT ?s ?name WHERE {{ ?s ub:advisor <{DEPT}Faculty0> . ?s ub:name ?name }}",
}
FORMS = {name: urlencode({"query": q}).encode() for name, q in QUERIES.items()}


def expected():
    # gen_lubm assigns student i to faculty i % 24000.
    def answer(rows):
        data = dict(head=dict(vars=list(rows[0])), results=dict(bindings=rows))
        return canonical(json.dumps(data).encode(), False)

    return {
        "q14": ANSWERS[Q14],
        "point": answer([dict(advisor=dict(type="uri", value=DEPT + "Faculty0"))]),
        "join": answer([dict(s=dict(type="uri", value=f"{DEPT}Student{i}"),
                             name=dict(type="literal", value=f"Student{i}"))
                        for i in range(0, 1_200_000, 24_000)]),
    }


@contextmanager
def server(binary, store, idle_ms=60_000, flags=()):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    cmd = [binary, "serve", store, str(port), "--disk", "--cache-mb=6144", "--no-stats", *flags]
    env = dict(os.environ, TRIPLELIGHT_HOST="127.0.0.1", TRIPLELIGHT_WRITE_IDLE_MS=str(idle_ms))
    proc = subprocess.Popen(cmd, env=env, stdout=subprocess.DEVNULL)
    try:
        ready(proc, port)
        yield proc, port
    finally:
        if proc.returncode is None:
            proc.kill()
            proc.wait()


def references(binary, store, work):
    oracle = expected()
    answers = {}
    with server(binary, store) as (_, port):
        for name, form in FORMS.items():
            _, body = drain(port, form)
            if canonical(body, False) != oracle[name]:
                raise RuntimeError(f"unexpected typed answer for {name}")
            answers[name] = dict(answer=oracle[name], bytes=len(body), wire_sha256=hashlib.sha256(body).hexdigest())
            (work / f"{name}.form").write_bytes(form)
            (work / f"{name}.json").write_bytes(body)
            del body
    return answers


def percentiles(latencies):
    values = sorted(latencies)
    n = len(values)
    return {"count": n, **{f"p{p}_ms": values[(p * n - 1) // 100] / 1e6
                            for p in (50, 95, 99) if n * (100 - p) >= 100}}


def concurrent(work, port, clients, case, rounds):
    cmd = [work / "client", str(port), str(clients), case, str(rounds)]
    # The server is reaped separately, after the client has exited.
    before = resource.getrusage(resource.RUSAGE_CHILDREN)
    raw = subprocess.check_output(cmd, text=True, cwd=work, timeout=1800)
    after = resource.getrusage(resource.RUSAGE_CHILDREN)
    client_cpu = (after.ru_utime - before.ru_utime + after.ru_stime - before.ru_stime) * 1000
    samples, warmup = [], []
    for line in raw.splitlines():
        phase, client, name, start, status, end = line.split()
        row = [int(client), name, int(start), int(status), int(end)]
        (warmup if phase == "warmup" else samples).append(row)
    wall = max(r[4] for r in samples) - min(r[2] for r in samples)
    queries = {}
    for name in QUERIES:
        latencies = [r[4] - r[2] for r in samples if r[1] == name]
        if latencies:
            queries[name] = dict(**percentiles(latencies), requests_per_s=len(latencies) * 1e9 / wall)
    scans, point, join = [queries.get(name, {}).get("count", 0) for name in ("q14", "point", "join")]
    if scans != (0 if case == "small" else rounds) or point != join:
        raise RuntimeError(f"incomplete {case} workload")
    if case == "burst":
        if not point:
            raise RuntimeError("no burst probes completed")
    elif point != {"large": 0, "small": rounds, "mixed": 8 * rounds}[case]:
        raise RuntimeError(f"incomplete {case} probes")
    return dict(warmup=warmup, samples=samples, wall_ms=wall / 1e6, client_cpu_ms=client_cpu, queries=queries,
                requests_per_s=len(samples) * 1e9 / wall,
                mean_in_flight=sum(r[4] - r[2] for r in samples) / wall)


def rss_kib(pid):
    status = Path(f"/proc/{pid}/status")
    if status.exists():
        return int(status.read_text().split("VmRSS:")[1].split()[0])
    return int(subprocess.check_output(["ps", "-o", "rss=", "-p", str(pid)]))


def slow(work, proc, port, stalled, idle_ms, answers):
    def checked(name):
        elapsed, body = drain(port, FORMS[name])
        if hashlib.sha256(body).hexdigest() != answers[name]["wire_sha256"]:
            raise RuntimeError(f"answer mismatch for {name}")
        return elapsed

    with (work / "q14.json").open("rb") as ref:
        prefix = ref.read(12 * 128 * 1024)

    def partial(stack, size):
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=180)
        stack.callback(conn.close)
        conn.connect()
        if size == 1:
            conn.sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4096)
        conn.request("POST", "/sparql", FORMS["q14"], {
            "Accept": "application/sparql-results+json", "Connection": "close",
            "Content-Type": "application/x-www-form-urlencoded",
        })
        resp = stack.enter_context(conn.getresponse())
        if resp.status != 200 or resp.read(size) != prefix[:size]:
            raise RuntimeError("incorrect partial response")

    before = checked("point")
    with ExitStack() as held:
        start = time.monotonic()
        for _ in range(stalled):
            partial(held, 1)
        rss = []
        for _ in range(4):
            time.sleep(.06)
            rss.append(rss_kib(proc.pid))
        setup = (time.monotonic() - start) * 1000
        if setup >= idle_ms:
            raise RuntimeError("stalled sockets may already have timed out, increase --idle-ms or reduce --stalled")
        blocked = checked("point")
    after = checked("point")
    for i in range(1, 13):
        with ExitStack() as stack:
            partial(stack, i * 128 * 1024)
    return dict(initial_point_ms=before, setup_ms=setup, held_rss_kib=rss, held_point_ms=blocked,
                released_point_ms=after, disconnects=12, final_q14_ms=checked("q14"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("store", type=Path)
    parser.add_argument("output", type=Path, help="report with raw samples (.json or .json.gz)")
    parser.add_argument("--cases", nargs="+", choices=["small", "large", "mixed", "burst", "slow"],
                        default=["mixed", "burst", "slow"])
    parser.add_argument("--clients", type=int, nargs="+", default=[8])
    parser.add_argument("--rounds", type=int, default=112)
    parser.add_argument("--stalled", type=int, default=4)
    parser.add_argument("--idle-ms", type=int, default=2500, help="write idle timeout in the slow case")
    parser.add_argument("--isolate", action="store_true", help="pass --isolate-streams to B only")
    args = parser.parse_args()
    flags = {"A": [], "B": ["--isolate-streams"] if args.isolate else []}
    if min(*args.clients, args.rounds, args.stalled, args.idle_ms) < 1:
        parser.error("need positive client, round, stalled reader and timeout values")
    if len(set(args.clients)) != len(args.clients) or len(set(args.cases)) != len(args.cases):
        parser.error("duplicate cases or client counts")
    if not (args.store / "MANIFEST").is_file() or (args.store / "CURRENT").exists():
        parser.error("provide the output of build-disk")
    binaries = {"A": args.baseline.resolve(), "B": args.candidate.resolve()}
    output = args.output.resolve()
    if output.is_relative_to(args.store.resolve()) or output in binaries.values():
        parser.error("provide a separate output outside the store")
    cases = [(name, clients) for name in args.cases if name != "slow" for clients in args.clients
             if name != "burst" or clients > 1]
    if any(n > args.rounds for _, n in cases):
        parser.error("provide at least one timed round per client")
    if "slow" in args.cases:
        cases.append(("slow", args.stalled + 1))
    if not cases:
        parser.error("burst needs at least two clients")
    source = Path(__file__).with_name("fairness_client.rs")
    boot = Path("/proc/sys/kernel/random/boot_id")
    report = dict(
        timestamp=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), kernel=platform.release(),
        boot=boot.read_text().strip() if boot.exists() else None, rayon_num_threads=os.getenv("RAYON_NUM_THREADS"),
        binary_sha256={k: sha256(v) for k, v in binaries.items()}, manifest_sha256=sha256(args.store / "MANIFEST"),
        driver_sha256=sha256(Path(__file__)),
        query_sha256={k: hashlib.sha256(q.encode()).hexdigest() for k, q in QUERIES.items()},
        order="ABBA", flags=flags, stats=False, cache_mib=6144, rounds=args.rounds, stalled=args.stalled, idle_ms=args.idle_ms,
        columns=["client", "query", "start_ns", "status_ns", "end_ns"], cases={},
    )
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp).resolve()
        if any(name != "slow" for name, _ in cases):
            report["rustc"] = subprocess.check_output(["rustc", "-V"], text=True).strip()
            subprocess.run(["rustc", "--edition=2024", "-O", source, "-o", work / "client"], check=True)
            report.update(client_source_sha256=sha256(source), client_sha256=sha256(work / "client"))
        report["answers"] = references(binaries["A"], args.store, work)
        for name, n in cases:
            key = f"{name}_{n}"
            row = report["cases"][key] = dict(clients=n, A=[], B=[])
            for tag in report["order"]:
                with server(binaries[tag], args.store, args.idle_ms if name == "slow" else 60_000, flags[tag]) as (proc, port):
                    if name == "slow":
                        sample = slow(work, proc, port, args.stalled, args.idle_ms, report["answers"])
                        # Three point probes, one complete Q14 and deliberately partial requests.
                        attempts = 4 + args.stalled + sample["disconnects"]
                        summary = sample["held_point_ms"]
                    else:
                        sample = concurrent(work, port, n, name, args.rounds)
                        attempts = len(sample["warmup"]) + len(sample["samples"])
                        summary = sample["queries"]
                    # Linux wait4 also sees validation memory inherited before exec.
                    peak = linux_peak(proc.pid)
                    usage = server_usage(stop(proc), attempts, peak)
                    if name == "slow":
                        del usage["server_cpu_ms_per_request"]
                sample.update(usage)
                row[tag].append(sample)
                print(key, tag, summary, usage["server_peak_kib"], "KiB", flush=True)
            report["complete"] = len(report["cases"]) == len(cases)
            if output.suffix == ".gz":
                output.write_bytes(gzip.compress(json.dumps(report).encode(), mtime=0))
            else:
                output.write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()
