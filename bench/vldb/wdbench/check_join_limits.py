#!/usr/bin/env python3
"""Verify exact expansion-suite receipts and report mean process medians in ms."""
import argparse
from collections import defaultdict
import hashlib
import json
from pathlib import Path
import re
import statistics

from join_limits import triples, workload


def require(ok, message):
    if not ok:
        raise ValueError(message)


def fixture():
    h = hashlib.sha256()
    for n, triple in enumerate(triples(), 1):
        h.update((triple + "\n").encode("ascii"))
    expected = {label: answer for label, _, _, answer in workload()}
    return h.hexdigest(), n, expected


def check(data, graph, wire):
    sha, n, answers = graph
    require(data["input_sha256"] == sha and data["policy"]["expected_triples"] == n,
            "different fixture")
    require(data["answers"] == answers, "different oracle")
    require(data["policy"]["memory_mb"] == 1 and data["policy"]["cache_mb"] == 32,
            "wrong budget or cache for expansion")
    require(all(re.fullmatch("[0-9a-f]{64}", f) for f in
                [data["builder"], data["manifest_sha256"], *data["binaries"].values()]),
            "missing file identity")
    require(set(data["binaries"]) == {"A", "B"} and
            data["binaries"]["A"] != data["binaries"]["B"], "expected distinct binaries")
    require(data["runs"] > 0 and [b["binary"] for b in data["blocks"]] == list("ABBA"),
            "incomplete process sequence")
    groups = defaultdict(list)
    for block in data["blocks"]:
        cases = [(i, name) for i in range(-2, data["runs"]) for name in answers]
        rows = block["samples"]
        require([(r["index"], r["case"]) for r in rows] == cases, "changed order or missing samples")
        times = defaultdict(list)
        for row in rows:
            name = row["case"]
            expected = answers[name]
            require(row["start"] == 1 and all(type(row[k]) is int and row[k] > 0
                                              for k in ("wall_ns", "ids_ns")),
                    f"{name} worker restart or invalid time")
            if expected is None:
                require(row["status"] == "memory_limit" and "typed" not in row
                        and "wire_sha256" not in row, f"{name} expected refusal")
            else:
                require(row["status"] == "ok" and row["typed"] == expected
                        and row["id_rows"] == expected[0], f"{name} wrong answer")
                digest = row["wire_sha256"]
                require(re.fullmatch("[a-f0-9]{64}", digest)
                        and wire.setdefault(name, digest) == digest, f"{name} inconsistent wire digest")
            if row["index"] >= 0:
                times[name].append(row["ids_ns"] / 1e6)
        groups[block["binary"]].append({k: statistics.median(v) for k, v in times.items()})
    return {k: [statistics.mean(b[k] for b in groups[arm]) for arm in "AB"] for k in answers}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("receipts", nargs="+", type=Path,
                        help="compare runs on one graph, boot and policy with a common candidate")
    args = parser.parse_args()
    graph = fixture()
    wire, identity = {}, {}
    for path in args.receipts:
        data = json.loads(path.read_text())
        for field in ("policy", "builder", "manifest_sha256", "kernel", "machine", "runs"):
            require(identity.setdefault(field, data[field]) == data[field], f"changed {field}")
        candidate = data["binaries"]["B"]
        require(identity.setdefault("B", candidate) == candidate, "candidate changed")
        if data.get("boot"):
            require(identity.setdefault("boot", data["boot"]) == data["boot"], "boot changed")
        else:
            print(f"{path.name} has no boot ID, check adjacent run receipts before pooling")
        times = check(data, graph, wire)
        print(f"{path.name} threads={data['threads']} memory={data['policy']['memory_mb']} MiB")
        for arm in "AB":
            blocks = [b for b in data["blocks"] if b["binary"] == arm]
            peaks = [b["peak_kib"] / 1024 for b in blocks if b["peak_kib"] is not None]
            cpu = [round(b["worker_cpu_s"], 3) for b in blocks]
            print(f"{arm} process peaks MiB={peaks} and CPU seconds={cpu}")
        for name, (a, b) in times.items():
            status = "refusal" if data["answers"][name] is None else "answer"
            print(f"{name:12} {status} {a:10.3f} {b:10.3f}")


if __name__ == "__main__":
    main()
