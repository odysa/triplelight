#!/usr/bin/env python3
"""Compare an ordinary HTTP coverage run to a separate bounded-drain run on one boot."""
import argparse
from collections import Counter
from pathlib import Path
import sys
from uuid import UUID

import audit
import audit_pack as wd
from audit_pack import encoded, parse, require, same, uint
import http_drain
from prepare import digest

REASONS = {"complete", "byte_limit", "deadline", "framing_or_transfer",
           "worker_exit", "worker_oom", "memory_pressure"}


def validate_record(row):
    if "drain" not in row:
        require(row["status"] != "oversized_bytes" or row.get("aborted") is True, "unexplained reuse")
        return
    record = row["drain"]
    require(record.keys() == {"reason", "payload_bytes", "cap_wall_ns", "discard_ns"} and record["reason"] in REASONS
            and all(uint(record[k]) for k in ("payload_bytes", "cap_wall_ns", "discard_ns"))
            and record["payload_bytes"] <= http_drain.LIMIT
            and record["cap_wall_ns"] + record["discard_ns"] == row["wall_ns"], "invalid discard receipt")
    reason = record["reason"]
    require(row["status"] == ("worker_oom" if reason == "worker_oom" else "oversized_bytes")
            and not {"typed", "http_ns", "bytes"} & row.keys() and row["aborted"] is (reason != "complete")
            and ("worker_exit" in row) == row["aborted"], "invalid cap disposition")
    if reason == "complete":
        require(record["discard_ns"] <= http_drain.TIMEOUT_NS and record["payload_bytes"] > 0
                and row["cgroup"]["oom_delta"] == row["cgroup"]["oom_kill_delta"] == 0, "unsafe reuse")


def summary(worker, rows):
    records = worker["outcomes"]
    stops = worker["segments"]
    return dict(coverage=audit.coverage(records, records), starts=worker["starts"],
                peak_bytes=max(s["peak_bytes"] for s in stops), oom_kills=sum(s["oom_kill"] for s in stops),
                wall_ns=sum(r["wall_ns"] for r in rows), aborts=sum(r.get("aborted", False) for r in rows))


def report(standard, trial, prior=None):
    baseline = wd.pack(standard, prior)
    require(list(baseline["modes"]) == ["http"], "HTTP control required")
    control = baseline["modes"]["http"]
    meta = parse((standard / "receipt.json").read_bytes())
    boot = str(UUID(meta["boot"]))
    require(boot == meta["boot"], "missing boot identity")
    raw = (standard / "samples.jsonl").read_bytes()
    require(digest(raw) == baseline["inputs_sha256"]["samples.jsonl"], "control drift")
    original = [parse(line) for line in raw.splitlines()]
    files = {k: (trial / k).read_bytes() for k in ("receipt.json", "samples.jsonl", "coverage.json", "cgroups.jsonl")}
    candidate = parse(files["receipt.json"])
    require(same(candidate["http_drain"], http_drain.policy()), "unrecognized drain mode")
    require(same(candidate, dict(meta, timestamp=candidate["timestamp"], http_drain=http_drain.policy())),
            "different controls, host or workload")
    require(all(files[k].endswith(b"\n") for k in ("samples.jsonl", "cgroups.jsonl")), "partial ledger")
    rows = [parse(line) for line in files["samples.jsonl"].splitlines()]
    leaves = [parse(line) for line in files["cgroups.jsonl"].splitlines()]
    recovery = {}
    for row in rows:
        validate_record(row)
        if "drain" in row:
            recovery[row["case"]] = row.pop("drain")
    # Validate the usual receipt fields under their original semantics. Only
    # this dedicated report recombines them with the checked recovery records.
    selected, _ = wd.common(candidate, False)
    modes, _ = wd.candidate(meta, rows, selected, leaves, parse(files["coverage.json"]), prior)
    worker = modes["http"]
    wd.resources(worker, list(control["outcomes"]))
    a, b = control["outcomes"], worker["outcomes"]
    return dict(format="wdbench-http-drain-v1", policy=http_drain.policy(), boot_sha256=digest(boot.encode()),
                control_sha256=baseline["inputs_sha256"], trial_sha256={k: digest(v) for k, v in files.items()},
                control=summary(control, original), trial=summary(worker, rows),
                shared=audit.join(a, b, a),
                changes={k: [audit.status(a[k]), audit.status(b[k])] for k in a if a[k] != b[k]},
                reasons=Counter(r["reason"] for r in recovery.values()),
                discard_ns=sum(r["discard_ns"] for r in recovery.values()), records=recovery)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("standard", type=Path)
    parser.add_argument("trial", type=Path)
    parser.add_argument("--reference", type=Path, help="same pack used to verify an in-run Jena gate")
    args = parser.parse_args()
    prior = parse(args.reference.read_bytes()) if args.reference else None
    data = report(args.standard, args.trial, prior)
    sys.stdout.buffer.write(encoded(data))
    if data["shared"]["mismatch_ids"]:
        raise SystemExit("typed answer mismatch")


if __name__ == "__main__":
    main()
