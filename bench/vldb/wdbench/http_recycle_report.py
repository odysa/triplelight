#!/usr/bin/env python3
"""Replay every alternating HTTP request, clock, cancellation and independent fixture check."""
import argparse
import gzip
from pathlib import Path
import re
import sys

from audit_pack import encoded, parse, require, same, sha, uint
import http_recycle as run
import http_drain
from prepare import digest


def timings(values):
    seq = sorted(values)
    return dict(n=len(seq), sum_ns=sum(seq), **{
        f"p{p}_ns": seq[(len(seq) * p - 1) // 100] for p in (50, 95, 99)
    })


def check_sample(row, name, arm, start, tail, timed):
    success = name == "sentinel" or arm == "reference"
    ordinary = arm == "abort"
    aborted = not success and (ordinary or tail == run.SMALL_TAIL)
    retire = not success and arm == "drain-recycle"
    expected = dict(case=name, status="ok" if success else "oversized_bytes", start=start, forced_recycle=retire)
    fields = set("start_ns stop_ns check_ns supervised_ns wall_ns".split())
    if success:
        raw, typed = run.reference(name)
        expected.update(typed=typed, bytes=len(raw))
        fields.add("http_ns")
    else:
        expected["aborted"] = aborted
    extras = set()
    if aborted:
        extras.add("worker_exit")
        exit_code = row["worker_exit"]
        require(exit_code is None or type(exit_code) is int and -255 <= exit_code <= 255, "worker exit")
    if not success and not ordinary:
        extras.add("drain")
        info = row["drain"]
        require(info.keys() == {"reason", "cap_wall_ns", "discard_ns", "payload_bytes"}
                and all(uint(info[k]) for k in info.keys() - {"reason"}) and info["payload_bytes"] <= tail
                and info["cap_wall_ns"] + info["discard_ns"] == row["wall_ns"], "drain accounting")
        require(info["reason"] == ("byte_limit" if aborted else "complete"), "unexpected disposition")
        if not aborted:
            require(info["discard_ns"] <= http_drain.TIMEOUT_NS and info["payload_bytes"] > 0, "late recovery")
            if timed:
                size = len(run.reference(name)[0])
                require(0 <= size - info["payload_bytes"] <= run.CAPPED, "impossible tail length")
    require(row.keys() == expected.keys() | fields | extras and same({k: row[k] for k in expected}, expected),
            "typed, case or cancellation drift")
    require(all(uint(row[k]) for k in fields) and 0 < row.get("http_ns", 1) <= row["wall_ns"]
            and row["wall_ns"] <= (run.LIMITS["timeout"] + run.LIMITS["grace"]) * 10**9
            and row["supervised_ns"] >= row["start_ns"] + row["wall_ns"] + row["stop_ns"]
            and (row["stop_ns"] > 0) == (aborted or retire)
            and (timed or row["start_ns"] == 0), "clock accounting")
    return int(aborted or retire)


def check_trial(trial, block, arm):
    rows = trial["rows"]
    require(trial.keys() == {"block", "arm", "rows", "batch_ns", "final_stop_ns"}
            and same([trial["block"], trial["arm"]], [block, arm]) and len(rows) == run.PAIRS * 2,
            "changed trial or schedule")
    start, fresh = 1, True
    for i, row in enumerate(rows):
        require((row["start_ns"] > 0) == fresh, "missing or extra startup")
        case = "sentinel" if i % 2 else "scan"
        fresh = check_sample(row, case, arm, start, http_drain.LIMIT, True)
        start += fresh
    require(uint(trial["final_stop_ns"], 1) and uint(trial["batch_ns"], 1)
            and trial["batch_ns"] >= trial["final_stop_ns"] + sum(r["supervised_ns"] + r["check_ns"] for r in rows),
            "whole-batch clock")


def check_transfer(sample, transfer, case, cap):
    raw, _ = run.reference(case)
    read = transfer["decoded_bytes"]
    done = sample["status"] == "ok" or sample.get("drain", {}).get("reason") == "complete"
    require(transfer.keys() == {"framing", "socket_bytes", "decoded_bytes", "body_sha256", "complete"}
            and transfer["framing"] in ("length", "chunked") and uint(read) and uint(transfer["socket_bytes"], read + 1)
            and transfer["complete"] is done and read <= len(raw) and (read == len(raw)) == done
            and digest(raw[:read]) == transfer["body_sha256"], "streaming fixture mismatch")
    discarded = sample.get("drain", {}).get("payload_bytes", 0)
    require(0 <= read - discarded <= cap, "invalid prefix")
    if sample["status"] == "oversized_bytes":
        require(cap < len(raw) and (transfer["framing"] == "chunked" or read == discarded), "cap crossing")
    return dict(framing=transfer["framing"], socket_bytes=transfer["socket_bytes"], decoded_bytes=read,
                discarded_bytes=discarded, full_ordered_wire_match=done)


def check_audit(item, name, arm, cap, tail):
    require(item.keys() == {"arm", "cap", "tail", "rows"}
            and same([item["arm"], item["cap"], item["tail"]], [arm, cap, tail]), "audit controls")
    scan, next_row = item["rows"]
    for row in (scan, next_row):
        require(row.keys() == {"sample", "transfer"}, "unexpected transfer fields")
    start = 1 + check_sample(scan["sample"], name, arm, 1, tail, False)
    stats = check_transfer(scan["sample"], scan["transfer"], name, cap)
    check_sample(next_row["sample"], "sentinel", arm, start, tail, False)
    check_transfer(next_row["sample"], next_row["transfer"], "sentinel", cap)
    return dict(case=name, arm=arm, cap_bytes=cap, tail_budget=tail, sentinel_start=start,
                status=scan["sample"]["status"], **stats)


def summarize(cells):
    rows = [r for cell in cells for r in cell["rows"]]
    scans, good = rows[::2], rows[1::2]
    batch = sum(c["batch_ns"] for c in cells)
    ready = [r["start_ns"] for r in rows if r["start_ns"]]
    totals = dict(start_ns=sum(ready), stop_ns=sum(r["stop_ns"] for r in rows) + sum(c["final_stop_ns"] for c in cells),
                  wall_ns=sum(r["wall_ns"] for r in rows), check_ns=sum(r["check_ns"] for r in rows))
    totals["other_ns"] = batch - sum(totals.values())
    return dict(attempts=len(rows), capped=len(scans), verified=len(good),
                starts=len(ready), restarts=len(ready) - len(cells),
                batch_ns=batch, parts=totals, submitted_per_s=round(len(rows) * 1e9 / batch, 6),
                verified_per_s=round(len(good) * 1e9 / batch, 6), startup=timings(ready),
                capped_exchange=timings(r["wall_ns"] for r in scans),
                successful_http=timings(r["http_ns"] for r in good),
                successful_supervised=timings(r["supervised_ns"] for r in good),
                discard_ns=sum(r.get("drain", {}).get("discard_ns", 0) for r in scans),
                discarded_bytes=sum(r.get("drain", {}).get("payload_bytes", 0) for r in scans),
                blocks_ns=[sum(c["batch_ns"] for c in cells if c["block"] == i) for i in range(len(run.ARMS))])


def report(ledger):
    require(ledger.keys() == {"settings", "binary_sha256", "system", "architecture", "python",
                              "socket_buffer_bytes", "trials", "transfers"}
            and uint(ledger["socket_buffer_bytes"], 1)
            and same(ledger["settings"], run.settings()) and sha(ledger["binary_sha256"])
            and all(re.fullmatch("[A-Za-z0-9_.-]{1,32}", ledger[k]) for k in ("system", "architecture", "python")),
            "configuration or worker identity")
    trials = ledger["trials"]
    for trial, slot in zip(trials, run.schedule(), strict=True):
        check_trial(trial, *slot)
    arms = {arm: summarize([t for t in trials if t["arm"] == arm]) for arm in run.ARMS}
    pairs = {}
    for left, right in (run.ARMS[:2], run.ARMS[1:], run.ARMS[::2]):
        a, b = arms[left], arms[right]
        pairs[f"{left}/{right}"] = dict(
            delta_ns=b["batch_ns"] - a["batch_ns"],
            parts_delta_ns={k: b["parts"][k] - a["parts"][k] for k in a["parts"]},
            batch_ratio_by_block=[round(x / y, 6) for x, y in zip(a["blocks_ns"], b["blocks_ns"])])
    audits = [check_audit(item, *slot)
              for item, slot in zip(ledger["transfers"], run.audit_schedule(), strict=True)]
    return dict(ledger_sha256=digest(encoded(ledger)), binary_sha256=ledger["binary_sha256"], arms=arms,
                comparisons=pairs, untimed_transfers=audits)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("ledger", type=Path)
    p.add_argument("--verify", type=Path)
    args = p.parse_args()
    raw = gzip.decompress(args.ledger.read_bytes())
    data = parse(raw)
    require(raw == encoded(data), "noncanonical ledger")
    result = encoded(report(data))
    if args.verify:
        require(args.verify.read_bytes() == result, "HTTP replay mismatch")
    else:
        sys.stdout.buffer.write(result)


if __name__ == "__main__":
    main()
