#!/usr/bin/env python3
"""Replay the numerical release without a store, network, database or third-party package."""
from hashlib import sha256
from pathlib import Path
import argparse
import json
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import design as d
import charts
import guide
import metrics


def fingerprint(root):
    result = sha256()
    for name in ("sessions.json", "attempts.csv"):
        body = d.read_bytes(root / name)
        result.update(len(body).to_bytes(8, "little"))
        result.update(body)
    return result.hexdigest()


def derived(root):
    header, rows = d.read_inputs(root)
    pairs, phases, lifecycle = metrics.tables(header, rows)
    mode = header["interface"]
    return {
        "pairs.csv": d.csv_bytes(pairs),
        "phases.csv": d.csv_bytes(phases),
        "lifecycle.csv": d.csv_bytes(lifecycle),
        "latency.svg": charts.timing(mode, pairs),
        "resources.svg": charts.lifecycle(mode, lifecycle),
        "repeats.svg": charts.transitions(mode, pairs),
        "README.md": guide.render(mode, pairs, phases, lifecycle),
    }


def check(root, pin=None):
    if pin is not None:
        d.require(fingerprint(root) == pin, "unexpected numerical inputs")
    head, rows = d.read_inputs(root)
    mode = head["interface"]
    pairs, _, lifecycle = metrics.tables(head, rows)
    for name, result in derived(root).items():
        d.require(d.read_bytes(root / name) == result, "derived file changed: " + name)
    report = {}
    for suite in d.suite_order(mode):
        by_suite = [r for r in lifecycle if r["suite"] == suite]
        observed = [r for r in pairs if r["suite"] == suite and r["strict_label"]]
        report[suite] = {
            "starts": len(by_suite),
            "gates": sum(r["gate_calls"] for r in by_suite),
            "gate_matches": sum(r["gate_matches"] for r in by_suite),
            "attempts": sum(r["attempts"] for r in by_suite),
            "matches": sum(r["matched"] for r in by_suite),
            "qualified_labels": len(observed) // 2,
            "warm_ratios": sum(r["ox_over_tl"] is not None for r in observed),
        }
    return {"interface": mode, "panels": report}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("study", choices=("owned", "http"))
    parser.add_argument("--pin", help="Optional independently retained fingerprint of the numerical inputs")
    args = parser.parse_args()
    print(json.dumps(check(d.ROOT / args.study, args.pin), indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
