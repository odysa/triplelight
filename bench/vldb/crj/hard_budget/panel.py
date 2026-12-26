"""Project a registered paired or meeting diagnostic to public counts only."""
import argparse
from collections import Counter
from dataclasses import replace
import json
from pathlib import Path

from ...wdbench.prepare import digest
from ..oracle.graph import LimitExceeded
from ..prefixes import subset
from ..prefixes.measure import WIDE, demand_identity
from ..prefixes.refine import Budget
from ..prefixes.report import check
from .tape import inspect


def audit(folder, stream, caps=None, *, expanded=False):
    report = subset.audit(folder, stream)
    check(report["panel"] == "crj" and report["private_bytes_checked"], "expected a private CRJ replay")
    _, rows = subset.load(folder)
    limits = replace(WIDE, extra_events=Budget().extra_events) if expanded else Budget()
    byte_limit = (128 if expanded else 16) << 20
    for request, row in zip(report["requests"], rows, strict=True):
        check(request["id"] == row["case"], "different request order")
        request["logical_caps"] = None
        if request["evidence"] != "identical_transcript" or request["status"] != "ok":
            request["inspection"] = "outside_verified_tapes"
            continue
        if request["events"] > limits.events or request["pairs"] > limits.pairs:
            request["inspection"] = "trace_limit"
            continue
        item = row["crj_tape"]
        check(item["records"] == 1 and 0 < item["bytes"] <= byte_limit, "expected one bounded record")
        stream.seek(item["offset"])
        raw = stream.read(item["bytes"])
        check(digest(raw) == request["trace_sha256"], "changed transcript")
        trace = json.loads(raw, object_pairs_hook=subset.unique)
        del raw
        check(trace["strategy"] == report["strategy"] and len(trace["events"]) == request["events"]
              and len(trace["pairs"]) == request["pairs"]
              and demand_identity(trace) == request["demand_sha256"], "different tape counters or demand")
        try:
            request["logical_caps"] = inspect(trace, caps, event_min=request["opt"], budget=limits)
            request["inspection"] = "priced"
        except LimitExceeded as exc:
            request["inspection"] = str(exc)
    report["inspections"] = Counter(r["inspection"] for r in report["requests"])
    report["inspection_limits"] = dict(pairs=limits.pairs, events=limits.events, bytes=byte_limit,
                                       extra_events=limits.extra_events, probes_per_pass=limits.intersections)
    return report


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path)
    cli.add_argument("--private", type=Path, required=True)
    cli.add_argument("--cap", type=int, action="append")
    cli.add_argument("--expanded", action="store_true", help="admit expanded traces up to 128 MiB")
    args = cli.parse_args()
    if args.cap is not None and min(args.cap) < 0:
        cli.error("caps must be nonnegative integers")
    with args.private.open("rb") as handle:
        print(json.dumps(audit(args.folder, handle, args.cap, expanded=args.expanded), sort_keys=True, indent=2))
