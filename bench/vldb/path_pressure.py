#!/usr/bin/env python3
"""Check HTTP path answers, memory refusals and recovery on one fixed graph.

The successful controls are also a modes.py suite. Their typed bags are
computed here from the generator parameters without running graph queries.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time

from modes import sha256
from products import digest, query
from run_queries import canonical, server

CASES = {
    "dense": "SELECT ?x WHERE { <urn:v0> <urn:p>+ ?x }",
    "inverse": "SELECT ?x WHERE { ?x <urn:p>+ <urn:v1> }",
    "cycle": "SELECT ?x WHERE { <urn:v0> (<urn:p>|<urn:back>)+ ?x }",
    "witnesses": "SELECT ?x WHERE { <urn:v0> <urn:p>/<urn:p>/<urn:tail> ?x }",
    "identities": "SELECT * WHERE { ?x <urn:absent>* ?y }",
    "fan-in": "SELECT ?x WHERE { ?x <urn:parent>+ <urn:v0> }",
    "replay": "SELECT * WHERE { ?i <urn:copies> <urn:v0> . <urn:v0> <urn:p>+ ?x }",
}
POINT = "SELECT ?x WHERE { <urn:v1> <urn:back> ?x }"


def graph(width, leaves):
    def edge(x, p, y):
        return f"<urn:v{x}> <urn:{p}> <urn:v{y}> .\n"

    yield edge(1, "back", 0)
    for i in range(width):
        yield edge(0, "p", 2 + i)
        yield edge(2 + width + i, "p", 1)
        for j in range(width):
            yield edge(2 + i, "p", 2 + width + j)
    # For each first-layer witness exactly one second-layer node has a tail.
    yield edge(2 + width, "tail", 1)
    for i in range(leaves):
        yield edge(2 + 2 * width + i, "parent", 0)
    for i in range(1024):
        yield edge(2 + 2 * width + i, "copies", 0)


def expected(width):
    def answers(values):
        return digest("x", ((i,) for i in values))

    return {
        "dense": answers(range(1, 2 + 2 * width)),
        "inverse": answers([0, *range(2, 2 + 2 * width)]),
        "cycle": answers(range(2 + 2 * width)),
        "witnesses": answers([1] * width),
    }


def peak(pid):
    p = Path(f"/proc/{pid}/status")
    return int(p.read_text().split("VmHWM:")[1].split()[0]) if p.exists() else None


def measure(binary, store, text, answer, runs):
    timings = []
    recovery = digest("x", [(0,)])
    with server(binary, store, True, query_memory_mib=1) as (url, pid):
        ready = peak(pid)
        for _ in range(runs + 2):
            code, body, ns = query(url, text)
            if answer is None:
                if code != 503 or not body.startswith(b"query needs more memory than its budget"):
                    raise ValueError(f"expected memory refusal, got {code}")
                status, body, _ = query(url, POINT)
                if status != 200 or canonical(body, False) != recovery:
                    raise ValueError("point lookup failed after refusal")
            elif code != 200 or canonical(body, False) != answer:
                raise ValueError(f"incorrect complete response, status {code}")
            timings.append(ns)
        return dict(warmup_ns=timings[:2], samples_ns=timings[2:], status=code,
                    ready_peak_kib=ready, server_peak_kib=peak(pid))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work", type=Path)
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--release", type=Path, required=True)
    parser.add_argument("--width", type=int, default=512)
    parser.add_argument("--leaves", type=int, default=200000)
    parser.add_argument("--runs", type=int, default=7)
    args = parser.parse_args()
    if not 64 <= args.width <= 1024 or not 65536 <= args.leaves <= 1000000 or args.runs < 1:
        parser.error("use width 64..1024, leaves 65536..1000000 and positive runs")
    binaries = dict(A=args.baseline / "triplelight", B=args.release / "triplelight")
    work = args.work
    queries = work / "queries"
    queries.mkdir(parents=True)
    data, store = work / "data.nt", work / "store"
    with data.open("x", encoding="ascii") as f:
        f.writelines(graph(args.width, args.leaves))
    oracle = expected(args.width)
    for key in oracle:
        (queries / f"{key}.rq").write_text(CASES[key] + "\n", encoding="ascii")
    subprocess.run([binaries["A"], "build-disk", data, store, "--build-external"], check=True)
    modes = work / "modes.json"
    subprocess.run([sys.executable, "-B", Path(__file__).with_name("modes.py"), queries, store, modes,
                    "--baseline", args.baseline, "--release", args.release, "--runs", str(args.runs)], check=True)
    measured = json.loads(modes.read_text())["queries"]
    if set(oracle) != set(measured) or any(measured[k]["answer"] != list(v) for k, v in oracle.items()):
        raise ValueError("typed bag mismatch in unbudgeted controls")
    boot = Path("/proc/sys/kernel/random/boot_id")
    report = dict(timestamp=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                  boot=boot.read_text().strip() if boot.exists() else None,
                  threads=os.getenv("RAYON_NUM_THREADS"), width=args.width, leaves=args.leaves,
                  data_sha256=sha256(data), manifest_sha256=sha256(store / "MANIFEST"), cache_mib=6144,
                  stats=True, query_memory_mib=1, order="ABBA", runs=args.runs, answers=oracle,
                  binaries={k: sha256(v) for k, v in binaries.items()}, queries={})
    for key, text in CASES.items():
        samples = []
        for tag in report["order"]:
            run = measure(binaries[tag], store, text, oracle.get(key), args.runs)
            samples.append(dict(label=tag, **run))
            print(key, tag, run["status"], run["server_peak_kib"], flush=True)
        report["queries"][key] = dict(query_sha256=hashlib.sha256(text.encode()).hexdigest(), samples=samples)
    (work / "pressure.json").write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()
