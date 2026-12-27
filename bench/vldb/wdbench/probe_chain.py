#!/usr/bin/env python3
"""Probe both native workers with exact, duplicate-sensitive answers and a late fallback."""

import argparse
from collections import Counter
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parent))
import paired_subset
import paired_trace


def require(value, message):
    if not value:
        raise ValueError(message)


def ring(n):
    for i in range(n):
        yield f"<urn:c{n}_{i}> <urn:p> <urn:c{n}_{(i+1) % n}> .\n"


def verify_body(payload, n):
    data = json.loads(payload)
    require(data["head"]["vars"] == ["x"], "projected variables")
    results = Counter()
    for row in data["results"]["bindings"]:
        require(row.keys() == {"x"} and row["x"].keys() == {"type", "value"}, "one typed binding")
        require(row["x"]["type"] == "uri", "expected IRI")
        results[row["x"]["value"]] += 1
    # Every vertex can reach every other vertex within its cycle. For
    # each x there are n independent choices at each hidden join.
    require(results == {f"urn:c{n}_{i}": n*n for i in range(n)}, "wrong cycle bag")


def rejects_conflict(base, mode, binary):
    env = {k: v for k, v in os.environ.items() if not k.startswith(("TL_", "TRIPLELIGHT_"))}
    env.update(TL_PHYSICAL="chain=off", TL_MEMORY_CHAIN="paid-pivots", TRIPLELIGHT_HOST="127.0.0.1")
    args = (["serve", base, "0", "--disk", "--no-stats", "--query-memory-mb=64"] if mode == "http"
            else [base, "64", "60", "64", "200000", "33554432"])
    process = subprocess.run([binary, *args], env=env, stdin=subprocess.DEVNULL, capture_output=True,
                             timeout=30)
    require(process.returncode != 0 and b"TL_MEMORY_CHAIN requires" in process.stderr
            and b"ready" not in process.stdout, "worker accepted conflicting chain settings")


def exercise(base, mode, binary, active, trace):
    argv = [str(base), str(base), str(base), "--case-list", "bindings", "--" + mode, str(binary),
            "--chain", "paid-pivots", "--max-rows", "200000", "--cache-mb", "64"]
    if active:
        argv.extend(["--memory-chain", "paid-pivots"])
    args = paired_subset.parser().parse_args(argv)
    args.anchor = args.cgroup = None
    args.trace_plan = trace
    args.expected_triples = 50
    args.timing = not trace
    with paired_subset.connect(mode, binary, args) as (worker, capture):
        for n in (3, 47, 3):
            query = f"PREFIX : <urn:> SELECT * WHERE {{ ?x :p*/:p*/:p* :c{n}_0 }}".encode()
            if capture:
                capture.begin()
            record, payload = worker.ask(query)
            require(record["status"] == "ok" and record["start"] == 1, f"{mode} {n} {record['status']}")
            verify_body(payload, n)
            outcome = "untraced"
            if capture:
                controls = {"chain": "paid-pivots", "memory_chain": args.memory_chain}
                t = capture.finish("baseline", None, controls)
                require(t["error"] is None, "incomplete diagnostic")
                events = [x for x in t["physical"] if x["axis"] == "chain"]
                require(len(events) == int(active), "missing or extra attempt")
                outcome = "off"
                if active:
                    event, = events
                    outcome = event["outcome"]
                    require(event["mode"] == "paid-pivots", "wrong policy")
                    expected = ("Complete", 27, 27) if n == 3 else ("RowLimit", 100000, 0)
                    stats = event["counters"]
                    require((outcome, stats["staged_rows"], stats["out"]) == expected, "incorrect commit")
            print(mode, int(active), n, n**3, outcome, flush=True)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("triplelight", type=Path)
    cli.add_argument("ids", type=Path)
    args = cli.parse_args()
    with TemporaryDirectory(prefix="budget-chain-") as tmp:
        root = Path(tmp)
        source, base = root/"graph.nt", root/"base"
        source.write_text("".join(ring(3)) + "".join(ring(47)), encoding="utf-8")
        subprocess.run([args.triplelight.resolve(), "build-disk", source, base], check=True)
        for mode, binary in (("ids", args.ids), ("http", args.triplelight)):
            rejects_conflict(base, mode, binary.resolve())
            for trace in (True, False):
                for active in (False, True):
                    exercise(base, mode, binary.resolve(), active, trace)


if __name__ == "__main__":
    main()
