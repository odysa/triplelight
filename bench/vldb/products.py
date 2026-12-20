#!/usr/bin/env python3
"""Measure disconnected joins and verify their exact bags and memory refusals.

Use two release directories containing triplelight and examples/embedded_bench.
The work directory must be new. The large refusal case has an upper bound of
1,048,576 rows even when the server under test delays its budget checks.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

from modes import sha256
from run_queries import canonical, server


def graph():
    for i in range(2048):
        yield f"<urn:v{i}> <urn:all> <urn:key> ."
        if i < 96:
            yield f"<urn:v{i}> <urn:left> <urn:key> ."
        if i < 512:
            yield f"<urn:v{i}> <urn:right> <urn:v{i % 32}> ."
            yield f"<urn:v{i}> <urn:link> <urn:v{i // 2}> ."


LEFT = "?a <urn:left> <urn:key> . "
RIGHT = "?b <urn:right> ?c ."
FULL = "SELECT ?a ?b ?c WHERE { " + LEFT + RIGHT + " }"
REFUSAL = FULL.replace("urn:left", "urn:all")
POINT = "SELECT ?a WHERE { ?a <urn:right> <urn:v0> }"
QUERIES = {
    "product": FULL,
    "reverse": "SELECT ?a ?b WHERE { " + LEFT + "?b <urn:right> <urn:v1> }",
    "repeated": "SELECT ?a ?b WHERE { " + LEFT + "?b <urn:right> ?b }",
    "connected": "SELECT ?a ?b WHERE { " + LEFT + "?b <urn:link> ?a }",
    "duplicate": "SELECT ?c WHERE { " + LEFT + RIGHT + " }",
    "exhausted": FULL + " OFFSET 49152",
}


def digest(names, values):
    rows = [{k: {"type": "uri", "value": f"urn:v{v}"} for k, v in zip(names, row, strict=True)}
            for row in values]
    return canonical(json.dumps({"head": {"vars": list(names)}, "results": {"bindings": rows}}).encode(), False)


def answers():
    return {
        "product": digest("abc", ((a, b, b % 32) for a in range(96) for b in range(512))),
        "reverse": digest("ab", ((a, b) for a in range(96) for b in range(1, 512, 32))),
        "repeated": digest("ab", ((a, b) for a in range(96) for b in range(32))),
        "connected": digest("ab", ((b // 2, b) for b in range(192))),
        "duplicate": digest("c", ((b % 32,) for _ in range(96) for b in range(512))),
        "exhausted": digest("abc", []),
    }


def query(url, text):
    req = urllib.request.Request(url, data=urllib.parse.urlencode({"query": text}).encode(),
                                 headers={"Accept": "application/sparql-results+json"})
    start = time.perf_counter_ns()
    try:
        with urllib.request.urlopen(req, timeout=60) as res:
            data = res.read()
            return res.status, data, time.perf_counter_ns() - start
    except urllib.error.HTTPError as e:
        with e:
            data = e.read()
            return e.code, data, time.perf_counter_ns() - start


def limit_test(binary, store, runs):
    samples = []
    after = digest("a", ((i,) for i in range(0, 512, 32)))
    with server(binary, store, True, query_memory_mib=1) as (url, pid):
        for _ in range(runs + 2):
            status, body, elapsed = query(url, REFUSAL)
            if status != 503 or not body.startswith(b"query needs more memory than its budget"):
                raise ValueError(f"expected memory refusal, got status {status}")
            samples.append(elapsed)
            status, body, _ = query(url, POINT)
            if status != 200 or canonical(body, False) != after:
                raise ValueError("point query failed after memory refusal")
        proc = Path(f"/proc/{pid}/status")
        peak = int(proc.read_text().split("VmHWM:")[1].split()[0]) if proc.exists() else None
    return dict(warmup_ns=samples[:2], rejection_ns=samples[2:], server_peak_kib=peak, point_answer=after)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("work", type=Path)
    p.add_argument("--baseline", type=Path, required=True)
    p.add_argument("--release", type=Path, required=True)
    p.add_argument("--runs", type=int, default=7)
    a = p.parse_args()
    if a.runs < 1:
        p.error("need positive runs")
    directory = a.work / "queries"
    directory.mkdir(parents=True)
    path, store = a.work / "data.nt", a.work / "store"
    path.write_text("".join(line + "\n" for line in graph()), encoding="ascii")
    for name, text in QUERIES.items():
        (directory / f"{name}.rq").write_text(text + "\n", encoding="ascii")
    bins = {"A": a.baseline / "triplelight", "B": a.release / "triplelight"}
    subprocess.run([bins["A"], "build-disk", path, store, "--build-external"], check=True)
    modes = a.work / "modes.json"
    subprocess.run([sys.executable, "-B", Path(__file__).with_name("modes.py"), directory, store, modes,
                    "--baseline", a.baseline, "--release", a.release, "--runs", str(a.runs)], check=True)
    data = json.loads(modes.read_text())
    truth = answers()
    if {k: v["answer"] for k, v in data["queries"].items()} != truth:
        raise ValueError("typed bag mismatch")
    checks = dict(input_sha256=sha256(path), answers=truth, query_memory_mib=1,
                  boot=data["boot"], rayon_num_threads=os.getenv("RAYON_NUM_THREADS"),
                  refusal_sha256=hashlib.sha256(REFUSAL.encode()).hexdigest(),
                  point_sha256=hashlib.sha256(POINT.encode()).hexdigest(), samples=[])
    for label in "ABBA":
        if sha256(bins[label]) != data["binaries"][label]["triplelight"]:
            raise ValueError("binary changed")
        checks["samples"].append(dict(label=label, **limit_test(bins[label], store, a.runs)))
    (a.work / "checks.json").write_text(json.dumps(checks, indent=2) + "\n")


if __name__ == "__main__":
    main()
