#!/usr/bin/env python3
"""Review p99 sample coverage after independently verifying a packed lifecycle receipt."""
import argparse
import json
from pathlib import Path
import sys
import zlib

if __package__:
    from . import lifecycle_receipt as receipt
else:
    import lifecycle_receipt as receipt


def process(trial, name, minimum, query_ns):
    row = dict(index=trial["index"], label=trial["label"], stage=name,
               status="not_started", enough_reads=False)
    stage = trial["stages"].get(name)
    if stage is None:
        return row
    windows = stage["windows"]
    base, overlap = windows["baseline"], windows["overlap"]
    active_ns = late = 0
    for sample in stage["samples"]:
        elapsed = sample["end_ns"] - sample["start_ns"]
        if sample["kind"] == "write":
            active_ns += elapsed
        elif sample["status"] == "Completed" and elapsed > query_ns:
            late += 1
    row.update(status=stage["status"], baseline_completed=base["Completed"],
               overlap_completed=overlap["Completed"], baseline_p50_ms=base["p50_ms"],
               baseline_p99_ms=base["p99_ms"], overlap_p99_ms=overlap["p99_ms"],
               nonoverlap_attempts=windows["concurrent_without_overlap"]["attempts"],
               worker_call_ms=active_ns / 1e6, completed_reads_over_query_ms=late,
               enough_reads=min(base["Completed"], overlap["Completed"]) >= minimum)
    return row


def review(source, minimum=100, expected_sha256=None):
    if type(minimum) is not int or minimum < 100:
        raise ValueError("at least 100 completed reads per process and window required")
    report = receipt.verify(source, allow_failed=True, expected_sha256=expected_sha256)
    query_ns = report["settings"]["query_ms"] * 1_000_000
    stages = ("wal", "compact")
    rows = [process(t, name, minimum, query_ns) for t in report["trials"] for name in stages]
    eligible = report["qualified"] and all(r["status"] == "Completed" and r["enough_reads"] for r in rows)
    # Reference verification has recomputed the paired ratios from all traces.
    ratios = None
    if eligible:
        ratios = {label: {s: arm["stages"][s]["paired_p99_ratio"] for s in stages}
                  for label, arm in report["by_arm"].items()}
    return dict(qualified=report["qualified"], p99_eligible=eligible, min_completed=minimum,
                settings=report["settings"], sha256=report["sha256"], outcomes=report["outcomes"],
                processes=rows, paired_p99_ratio=ratios)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path, help="packed .json.gz from lifecycle_receipt.py")
    parser.add_argument("--sha256", help="independently recorded archive digest")
    parser.add_argument("--min-completed", type=int, default=100, help="per process in each window, at least 100")
    args = parser.parse_args(argv)
    try:
        result = review(args.archive, args.min_completed, args.sha256)
    except (OSError, ValueError, TypeError, KeyError, IndexError, EOFError, zlib.error, ArithmeticError) as error:
        print(f"Invalid lifecycle receipt or threshold ({error})", file=sys.stderr)
        return 2
    print(json.dumps(result, allow_nan=False))
    return 0 if result["p99_eligible"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
