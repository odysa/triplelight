#!/usr/bin/env python3
"""Audit contiguous OSP reads and separate execution from worker overhead."""
import argparse
from collections import defaultdict
import json
from pathlib import Path

from check_donor import artifacts, summarize
import donor_runs
import edge_runs


def overhead(samples):
    buckets = defaultdict(list)
    for row in samples:
        if row["kind"] == "query" and row["mode"] == "ids":
            phase = "repeated" if row["repeat"] else "first"
            buckets[f"{row['panel']}/{row['arm']}/{phase}"].append(row)
    result = {}
    for name, rows in buckets.items():
        outside = sorted(r["wall_ns"] - r["ids_ns"] for r in rows)
        result[name] = dict(
            calls=len(rows), ids_ns=sum(r["ids_ns"] for r in rows),
            wall_ns=sum(r["wall_ns"] for r in rows),
            outside_ns=sum(outside), answer_bytes=sum(r["bytes"] for r in rows),
            **{f"p{q}_outside_ns": outside[(q*len(rows)-1)//100] for q in (50, 95, 99)})
    return result


def verify(root, protocol=donor_runs):
    data = artifacts(root, ("setup.json", "samples.jsonl", "frames.json"))
    samples = list(map(json.loads, data["samples.jsonl"].splitlines()))
    result = summarize(json.loads(data["setup.json"]), json.loads(data["frames.json"]),
                       samples, protocol)
    return dict(result, worker_overhead=overhead(samples))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--boundaries", action="store_true")
    args = parser.parse_args()
    print(json.dumps(verify(args.root, edge_runs if args.boundaries else donor_runs),
                     indent=2, sort_keys=True))
