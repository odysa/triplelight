"""Offline receipt replay. Validity covers the assignment and answers, never activation."""

from collections import Counter
from pathlib import Path
import argparse
import csv
import os
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import evidence
import metrics
import pins
import protocol as p


def export(path, rows):
    with path.open("x", encoding="utf-8", newline="") as out:
        if rows:
            writer = csv.DictWriter(out, fieldnames=list(rows[0]), delimiter="\t", lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)


def append(calls, job, state, grade=None):
    for i, turn in enumerate(("first", "repeat")):
        detail = grade["details"][i] if grade else {}
        status = detail.get("status", "unissued")
        row = dict(**job, turn=turn, worker=state, driver_status=status,
                   response="invalid" if status == "ok" and "error" in detail else status,
                   analysis_ns="")
        for k in ("ns", "wall_ns", "body", "size", "rows", "ordered", "bag", "jena", "error"):
            row[k] = detail.get(k)
        calls.append(row)


def inspect(root, reg, job, entry=None):
    dest = evidence.folder(root, job)
    path, err = dest/"worker.json", dest/"stderr"
    p.check(not dest.is_symlink() and not path.is_symlink() and not err.is_symlink(), "aliased slot")
    p.check(path.stat().st_size <= 1 << 20 and err.stat().st_size <= pins.DISK["file_bytes"],
            "worker receipt size")
    if entry:
        p.check(type(entry["receipt"]) is str, "missing slot digest")
    rec = p.read(path, entry["receipt"] if entry else None)
    log = err.read_bytes()
    p.check(p.sha(log) == rec["log_sha"], "stderr drift")
    if entry:
        p.check(path.stat().st_size + len(log) == entry["bytes"], "accounted bytes")
        p.check({x.name for x in dest.iterdir()} == {"worker.json", "stderr", "scratch"}
                and not (dest/"scratch").is_symlink(), "slot inventory")
        if rec["scratch_empty"]:
            p.check(not any((dest/"scratch").iterdir()), "unexpected scratch")
    return rec, evidence.inspect(reg, job, rec, log)


def recover(root, reg, calls):
    """Read available evidence even after an interruption. Never assign analysis time."""
    workers = []
    for job in reg["jobs"]:
        try:
            _, grade = inspect(root, reg, job)
            append(calls, job, "unsealed", grade)
            workers.append(dict(**job, errors=grade["errors"]))
        except (OSError, TypeError, KeyError, ValueError, RecursionError) as error:
            append(calls, job, "unrecovered")
            workers.append(dict(**job, errors=[type(error).__name__]))
    return workers


def coverage(calls):
    counts = []
    for phase in ("before", "timed", "after"):
        for mode in p.MODES:
            rows = [r for r in calls if r["phase"] == phase and r["mode"] == mode]
            issued = sum(r["response"] != "unissued" for r in rows)
            correct = sum(r["response"] == "ok" for r in rows)
            counts.append(dict(phase=phase, mode=mode, assigned=len(rows), issued=issued,
                               complete=correct, failed=issued-correct, unissued=len(rows)-issued,
                               timeouts=sum(r["response"] in ("timeout", "client_timeout") for r in rows)))
    return counts


def sealed(root, reg, pin, close, calls):
    final = p.read(root/"close.json", close)
    p.check(type(final["begin"]) is str, "missing start digest")
    first = p.read(root/"begin.json", final["begin"])
    p.check(pin == first["reg"] == final["reg"] and first["exclusive"] is True
            and reg["host"]["boot"] == first["boot"] and
            (final["boot"] == first["boot"] if final["drift"] is None else final["boot"] is None),
            "registration or boot")
    raw = (root/"index.jsonl").read_bytes()
    p.check(p.sha(raw) == final["ledger"], "changed ledger")
    previous, charged = first["tick"], 8 << 20
    workers, issued = [], set()
    failed, stopped = False, ""
    for job, body in zip(reg["jobs"], raw.splitlines(keepends=True), strict=True):
        entry = p.decode(body)
        p.check(p.wire(entry) == body and entry["slot"] == job["slot"], "slot order")
        guard_failed = job["block"] == 0 and job["position"] == 0 and failed
        if "blocked" in entry:
            reason = entry["blocked"]
            p.check(reason in ("session limit", "disk limit", "scratch retained",
                               "executable drift", "guard failure") and (not stopped or reason == stopped),
                    "inconsistent stop")
            if not stopped:
                p.check((reason == "guard failure") == guard_failed, "guard boundary")
            stopped = reason
            append(calls, job, reason)
            workers.append(dict(**job, blocked=reason))
            continue
        p.check(not stopped and not guard_failed and charged + (5 << 20) <= pins.DISK["session_bytes"],
                "work after stop")
        rec, grade = inspect(root, reg, job, entry)
        issued.add(evidence.folder(root, job).name)
        charged += entry["bytes"]
        p.check(previous <= rec["start"] < rec["end"] and grade["errors"] == entry["errors"],
                "overlap or different grade")
        previous = rec["end"]
        failed |= bool(grade["errors"])
        if not rec["scratch_empty"]:
            stopped = "scratch retained"
        append(calls, job, "invalid" if grade["errors"] else "verified", grade)
        row = dict(**job, errors=grade["errors"], receipt=entry["receipt"],
                   open_ns=rec["ready_ns"]-rec["start"], elapsed_ns=rec["end"]-rec["start"])
        for field in ("rss", "exit", "user_us", "kernel_us", "load_before", "load_after"):
            row[field] = rec.get(field)
        workers.append(row)

    p.check(previous <= final["tick"] and len(calls) == 2*len(reg["jobs"])
            and issued == {k.name for k in (root/"workers").iterdir()}, "coverage")
    elapsed = final["tick"] - first["tick"]
    valid = (not failed and not stopped and final["drift"] is None
             and 0 < elapsed <= pins.BUDGET*10**9)
    return dict(valid=valid, stopped=stopped, recheck_failure=final["drift"],
                elapsed_ns=elapsed, workers=workers)


def analyze(root, pin, close):
    reg = p.read(root/"plan.json", pin)
    pins.verify(reg)
    calls, pairs = [], []
    if close:
        report = sealed(root, reg, pin, close, calls)
    else:
        report = dict(valid=False, stopped="unsealed", workers=recover(root, reg, calls))
    report.update(plan=pin, close=close, panel=reg["panel"], blocks=reg["blocks"],
                  query_pins=reg["queries"], coverage=coverage(calls), activation="external_required",
                  performance_claim_allowed=False, responses=dict(Counter(r["response"] for r in calls)))
    if report["valid"]:
        for row in calls:
            if row["phase"] == "timed":
                row["analysis_ns"] = row["ns"]
        summary, pairs = metrics.compare(reg, calls, report["workers"])
        report.update(summary)
    return report, calls, pairs


def write(root, pin, close, out):
    report, calls, pairs = analyze(root, pin, close)
    out.mkdir(mode=0o700)
    contrasts = []
    for item in report.get("contrasts", []):
        scalars = {k: v for k, v in item.items() if not isinstance(v, list)}
        for order in ("trial_first", "control_first"):
            scalars.setdefault(order, "")
        contrasts.append(scalars)
    for name, data in (("calls", calls), ("pairs", pairs), ("coverage", report["coverage"]),
                       ("contrasts", contrasts)):
        export(out/(name+".tsv"), data)
    print("report SHA-256", p.save(out/"report.json", report))
    if not report["valid"]:
        raise SystemExit(2)
    print("Complete and correct. Descriptive timing only. Independent route confirmation required.")


if __name__ == "__main__":
    os.umask(0o077)
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("root", type=Path)
    ap.add_argument("--pin", required=True)
    ap.add_argument("--close")
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    write(args.root, args.pin, args.close, args.out)
