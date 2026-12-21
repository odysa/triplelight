#!/usr/bin/env python3
"""Summarize raw tail-query trials without pooling interfaces, processes or unmatched attempts."""
import argparse
from collections import defaultdict
import hashlib
import json
import math
from pathlib import Path
from statistics import median


def distribution(values):
    if not values:
        return None
    if not all(type(x) in (float, int) and 0 < x < math.inf for x in values):
        raise ValueError("invalid latency")
    ordered = sorted(values)
    n = len(ordered)
    return dict(n=n, median_ms=median(ordered), p95_ms=ordered[math.ceil(.95 * n) - 1],
                p99_ms=ordered[math.ceil(.99 * n) - 1], serial_qps=1000 * n / sum(values),
                p95_is_max=n < 20, p99_is_max=n < 100)


def summarize(report, control):
    expected = report["reference"]["answers"]
    isolated = report["cache_scope"] == "fresh process per query"
    if set(expected) != set(report["query_sha256"]):
        raise ValueError("query manifest differs from oracle")
    groups = defaultdict(dict)
    failed = []
    for attempt in report["attempts"]:
        key = (attempt["mode"], attempt["arm"])
        turn = attempt["turn"]
        if turn in groups[key]:
            raise ValueError("duplicate turn")
        groups[key][turn] = None
        if not attempt.get("success"):
            failed.append(dict(mode=key[0], arm=key[1], turn=turn))
            continue
        outputs = attempt["queries"]
        if {q: v["rows_sha256"] for q, v in outputs.items()} != expected:
            raise ValueError("recorded success differs from arithmetic oracle")
        for sample in outputs.values():
            if len(sample["warmup_ms"]) != 2 or not sample["timed_ms"]:
                raise ValueError("incomplete samples")
            distribution(sample["warmup_ms"])
            distribution(sample["timed_ms"])
        groups[key][turn] = outputs
    if not groups:
        raise ValueError("no attempts")
    records = []
    for (mode, arm), blocks in groups.items():
        reference = groups.get((mode, control), {})
        paired = sorted(t for t, b in blocks.items() if b and reference.get(t))
        for query in expected:
            runs = [b[query] for b in blocks.values() if b]
            # Compare the median within each corresponding pass before
            # summarizing ratios. Never replace failure by a timing value.
            ratios = [median(blocks[t][query]["timed_ms"]) / median(reference[t][query]["timed_ms"])
                      for t in paired]
            peak = [s["server_peak_kib"] for s in runs if "server_peak_kib" in s]
            records.append(dict(mode=mode, arm=arm, query=query, successful_passes=len(runs),
                                attempted_passes=len(blocks), paired_turns=paired,
                                paired_latency_ratios=ratios, median_ratio=median(ratios) if ratios else None,
                                warm=distribution([x for s in runs for x in s["timed_ms"]]),
                                first_process_request=distribution([s["warmup_ms"][0] for s in runs])
                                if isolated else None,
                                server_high_water_kib=max(peak) if peak else None))
    return dict(control=control, os_pages=report["os_pages"], boot=report["boot"],
                cache_scope=report["cache_scope"], failed_attempts=failed, summaries=records)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--control", default="off")
    args = parser.parse_args()
    raw = args.input.read_bytes()
    result = summarize(json.loads(raw), args.control)
    result["input_sha256"] = hashlib.sha256(raw).hexdigest()
    with args.output.open("x") as out:
        json.dump(result, out, indent=2)
        out.write("\n")
    if result["failed_attempts"]:
        raise SystemExit("failed attempts retained")


if __name__ == "__main__":
    main()
