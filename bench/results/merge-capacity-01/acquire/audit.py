"""Verify a closed 468 campaign offline. Never infer routes on uninstrumented calls."""

import argparse
from collections import Counter
import csv
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import evidence
import metrics
import pins
import protocol as p


def export(path, rows):
    with path.open("x", encoding="utf-8", newline="") as f:
        if rows:
            t = csv.DictWriter(f, fieldnames=list(rows[0]), delimiter="\t", lineterminator="\n")
            t.writeheader()
            t.writerows(rows)


def append_slots(rows, job, status, grade=None):
    for i, item in enumerate(job["turns"]):
        data = grade["details"][i] if grade else {}
        route = data.get("route")
        cache = route["cache"][2] if route else [""]*5
        rows.append(dict(slot=job["slot"], phase=job["phase"], panel=job["panel"],
                         cache_mb=job["cache_mb"], arm=job["arm"], block=job["block"], pos=i, **item,
                         worker=status, response=data.get("status", "unissued"),
                         ns=data.get("ns", ""), credit_ns="", wall_ns=data.get("wall_ns", ""),
                         body=data.get("body", ""), bag=data.get("bag", ""), ordered=data.get("ordered", ""),
                         route=route["route"] if route else "",
                         **dict(zip(metrics.COUNTERS, cache, strict=True))))


def recovery(root, reg, pin):
    """Read only recoverable slots, never promote an unsealed attempt."""
    slots = []
    for job in reg["jobs"]:
        dest = evidence.folder(root, job)
        try:
            receipt = p.read(dest/"worker.json")
            grade = evidence.inspect(reg, job, receipt, (dest/"stderr").read_bytes())
        except (OSError, ValueError, TypeError, KeyError, AttributeError, IndexError):
            append_slots(slots, job, "unsealed_unknown")
        else:
            append_slots(slots, job, "unsealed", grade)
    return dict(valid=False, reason="no close pin", plan=pin), slots, []


def boundaries(root, pin, reg, close):
    final = p.read(root/"close.json", close)
    first = p.read(root/"begin.json", final["begin"])
    p.check(type(first["tick"]) is int and type(final["tick"]) is int and
            0 < first["tick"] < final["tick"], "invalid session clock")
    p.check(type(first["utc"]) is type(final["utc"]) is int and
            0 < first["utc"] < final["utc"], "invalid UTC session boundary")
    p.check(pin == first["reg"] == final["reg"] and first["exclusive"] is True and
            reg["host"]["boot"] == first["boot"] and
            (final["boot"] == first["boot"] if final["drift"] is None else final["boot"] is None),
            "registration or boot changed")
    raw = (root/"index.jsonl").read_bytes()
    p.check(p.sha(raw) == final["ledger"], "index changed")
    return first, final, raw


def analyze(root, pin, close):
    reg = p.read(root/"plan.json", pin)
    pins.verify(reg)
    if not close:
        return recovery(root, reg, pin)
    first, final, raw = boundaries(root, pin, reg, close)
    slots, roster, workers, signals = [], [], [], []
    previous = first["tick"]
    stopped, size = "", 0
    for job, body in zip(reg["jobs"], raw.splitlines(keepends=True), strict=True):
        entry = p.decode(body)
        p.check(body == p.wire(entry) and type(entry["slot"]) is int and entry["slot"] == job["slot"],
                "index order")
        p.check(set(entry) in ({"slot", "blocked"}, {"slot", "receipt", "errors"}), "index format")
        failed = (roster and roster[-1][1]["errors"]) or evidence.coherence(roster)
        if "blocked" in entry:
            reason = entry["blocked"]
            p.check(reason in ("worker failure", "session limit", "raw limit") and
                    (not stopped or reason == stopped), "unknown stop reason")
            if not stopped:
                expected = "worker failure" if failed else "raw limit" if size > pins.RAW_LIMIT else "session limit"
                p.check(reason == expected, "false worker stop")
                if reason == "session limit":
                    p.check(not pins.in_session(final["tick"]-first["tick"],
                                                    final["utc"]-first["utc"], pins.RESERVE),
                            "false session stop")
            stopped = reason
            append_slots(slots, job, stopped)
            workers.append(entry)
            continue
        p.check(not stopped and not failed and size <= pins.RAW_LIMIT, "work after stop")
        dest = evidence.folder(root, job)
        receipt = p.read(dest/"worker.json", entry["receipt"])
        log = (dest/"stderr").read_bytes()
        size += len(log)+len(p.wire(receipt))
        p.check(p.sha(log) == receipt["log_sha"], "stderr drift")
        p.check(previous <= receipt["start"] < receipt["end"], "worker overlap")
        previous = receipt["end"]
        grade = evidence.inspect(reg, job, receipt, log)
        p.check(grade["errors"] == entry["errors"], "different grade")
        roster.append((job, grade))
        append_slots(slots, job, "invalid" if grade["errors"] else "verified", grade)
        workers.append(dict(**entry, rss=receipt.get("rss"), phase=job["phase"],
                            panel=job["panel"], cache_mb=job["cache_mb"], arm=job["arm"],
                            block=job["block"], user_us=receipt.get("user_us"),
                            kernel_us=receipt.get("kernel_us"), exit=receipt.get("exit"),
                            load_before=receipt["load_before"], load_after=receipt["load_after"],
                            open_ns=receipt["ready_ns"]-receipt["start"],
                            elapsed_ns=receipt["end"]-receipt["start"]))
        if job["trace"]:
            signals.append(dict(slot=job["slot"], phase=job["phase"], cache_mb=job["cache_mb"],
                                panel=job["panel"], arm=job["arm"],
                                calls=[item.get("route") for item in grade["details"]]))
    p.check(final["tick"] >= previous and len(slots) == 972 and
            type(final["raw_bytes"]) is int and final["raw_bytes"] == size, "invalid coverage")
    drift = evidence.coherence(roster)
    elapsed = final["tick"]-first["tick"]
    valid = (not stopped and final["drift"] is None and len(roster) == 324 and not drift
             and not any(g["errors"] for _, g in roster)
             and pins.in_session(elapsed, final["utc"]-first["utc"]) and size <= pins.RAW_LIMIT)
    report = dict(plan=pin, close=close, valid=valid, workers=workers, drift=drift, routes=signals,
                  capacities=list(p.CAPACITIES), predictions=reg["predictions"],
                  forecasts=reg["forecasts"], forecast_table=reg["forecast_table"], raw_bytes=size,
                  heldout_drift=evidence.coherence(roster, heldout=True),
                  utc_elapsed_ns=final["utc"]-first["utc"],
                  recheck_failure=final["drift"], stopped=stopped, elapsed_ns=elapsed,
                  worker_slots=dict(Counter(row["worker"] for row in slots)),
                  responses=dict(Counter(row["response"] for row in slots)))
    pairs = []
    if valid:
        report["diagnostics"] = metrics.diagnostic_pairs(slots)
        for row in slots:
            if row["phase"] == "timed":
                row["credit_ns"] = row["ns"]
        pairs = metrics.paired_rows(slots)
        (report["contrasts"], report["profiles"], report["controls"],
         report["crossings"]) = metrics.compare(pairs)
        report["timing_hypotheses"] = metrics.hypotheses(report["contrasts"], report["crossings"])
        report["processes"] = metrics.processes(workers)
    return report, slots, pairs


if __name__ == "__main__":
    os.umask(0o077)
    ap = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    ap.add_argument("root", type=Path)
    ap.add_argument("--pin", required=True)
    ap.add_argument("--close")
    ap.add_argument("--out", required=True, type=Path)
    args = ap.parse_args()
    summary, slots, pairs = analyze(args.root, args.pin, args.close)
    args.out.mkdir(mode=0o700)
    export(args.out/"calls.tsv", slots)
    export(args.out/"pairs.tsv", pairs)
    export(args.out/"diagnostics.tsv", summary.get("diagnostics", []))
    print("report SHA-256", p.save(args.out/"report.json", summary))
    if not summary["valid"]:
        raise SystemExit(2)
