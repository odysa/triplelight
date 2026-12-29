"""Replay sealed worker evidence without source checkout, snapshot, binaries, or services."""

from collections import Counter
import argparse
import csv
import math
import os
from pathlib import Path
from statistics import geometric_mean, median
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import evidence
import pins
import protocol as p


def export(path, rows):
    with path.open("x", encoding="utf-8", newline="") as f:
        if rows:
            t = csv.DictWriter(f, fieldnames=list(rows[0]), delimiter="\t", lineterminator="\n")
            t.writeheader()
            t.writerows(rows)


def rank(values):
    v = sorted(values)
    return {f"p{q}": v[math.ceil(q*len(v)/100)-1] for q in (50, 95, 99)}


def compare(slots):
    obs = {(r["mode"], r["turn"], r["case"], r["arm"], r["block"]): r["credit_ns"]
           for r in slots if r["phase"] == "timed"}
    p.check(len(obs) == 864 and all(type(v) is int and v > 0 for v in obs.values()),
            "timing support")
    contrasts, pairs, profiles = [], [], []
    for mode in p.MODES:
        for turn in (0, 1):
            def times(name, arm):
                return [obs[mode, turn, name, arm, b] for b in range(12)]
            for arm in p.ARMS:
                vals = [t for name in p.CASES for t in times(name, arm)]
                profiles.append(dict(mode=mode, turn=turn, arm=arm, n=len(vals),
                                     service_qps=len(vals)*1e9/sum(vals), **rank(vals)))
            for name in p.CASES:
                for trial, control in ("FO", "OU", "US", "FS", "OS", "FU"):
                    x, y = times(name, trial), times(name, control)
                    ratios = [a/b for a, b in zip(x, y, strict=True)]
                    desc = dict(mode=mode, turn=turn, case=name, trial=trial, control=control)
                    for b, ratio in enumerate(ratios):
                        pairs.append(dict(**desc, block=b, trial_ns=x[b], control_ns=y[b],
                                          ratio=ratio, loss=int(ratio > 1)))
                    mirrors = [math.sqrt(ratios[b]*ratios[b+1]) for b in range(0, 12, 2)]
                    leave_out = [geometric_mean(mirrors[:i]+mirrors[i+1:]) for i in range(6)]
                    contrasts.append(dict(
                        **desc, trial_ns=rank(x), control_ns=rank(y), ratios=ratios,
                        sum_ratio=sum(x)/sum(y), median_ratio=median(ratios),
                        geometric_mean=geometric_mean(ratios),
                        slower=sum(r > 1 for r in ratios), ties=ratios.count(1),
                        worst=max(ratios), mirror_means=mirrors, leave_one_pair_out=leave_out,
                        even_blocks=geometric_mean(ratios[::2]), odd_blocks=geometric_mean(ratios[1::2])))
    return contrasts, pairs, profiles


def append_slots(rows, job, status, grade=None):
    for i, name in enumerate(job["cases"]):
        data = grade["details"][i] if grade else {}
        route = data.get("route")
        rows.append(dict(slot=job["slot"], phase=job["phase"], mode=job["mode"],
                         arm=job["arm"], block=job["block"], case=name, pos=i % 3,
                         turn=i//3, worker=status, response=data.get("status", "unissued"),
                         ns=data.get("ns", ""), credit_ns="", wall_ns=data.get("wall_ns", ""),
                         body=data.get("body", ""), bag=data.get("bag", ""),
                         ordered=data.get("ordered", ""), route=route["route"] if route else ""))


def analyze(root, pin, close):
    reg = p.read(root/"plan.json", pin)
    pins.verify(reg)
    slots, roster, workers, signals = [], [], [], []
    if not close:
        for job in reg["jobs"]:
            append_slots(slots, job, "unsealed")
        return dict(valid=False, reason="no close pin"), slots, []
    final = p.read(root/"close.json", close)
    first = p.read(root/"begin.json", final["begin"])
    p.check(pin == first["reg"] == final["reg"] and first["exclusive"] is True and
            reg["host"]["boot"] == first["boot"] and
            (final["boot"] == first["boot"] if final["drift"] is None else final["boot"] is None),
            "registration or boot changed")
    raw = (root/"index.jsonl").read_bytes()
    p.check(p.sha(raw) == final["ledger"], "index changed")
    previous = first["tick"]
    stopped = ""
    for job, body in zip(reg["jobs"], raw.splitlines(keepends=True), strict=True):
        entry = p.decode(body)
        p.check(body == p.wire(entry) and entry["slot"] == job["slot"], "index order")
        if "blocked" in entry:
            status = entry["blocked"]
            p.check(status in ("diagnostic screen", "session limit") and
                    (not stopped or status == stopped), "unknown stop reason")
            if not stopped and status == "diagnostic screen":
                p.check(job["slot"] == 12 and (any(g["errors"] for _, g in roster)
                                               or evidence.coherence(roster)), "false diagnostic stop")
            stopped = status
            append_slots(slots, job, status)
            workers.append(entry)
            continue
        p.check(not stopped, "work after stop")
        dest = evidence.folder(root, job)
        receipt = p.read(dest/"worker.json", entry["receipt"])
        log = (dest/"stderr").read_bytes()
        p.check(p.sha(log) == receipt["log_sha"], "stderr drift")
        p.check(previous <= receipt["start"] < receipt["end"], "worker overlap")
        previous = receipt["end"]
        grade = evidence.inspect(reg, job, receipt, log)
        p.check(grade["errors"] == entry["errors"], "different grade")
        roster.append((job, grade))
        append_slots(slots, job, "invalid" if grade["errors"] else "verified", grade)
        workers.append(dict(**entry, rss=receipt.get("rss"), phase=job["phase"],
                            mode=job["mode"], arm=job["arm"], block=job["block"],
                            user_us=receipt.get("user_us"), kernel_us=receipt.get("kernel_us"),
                            open_ns=receipt["ready_ns"]-receipt["start"],
                            elapsed_ns=receipt["end"]-receipt["start"]))
        if job["trace"]:
            signals.append(dict(slot=job["slot"], startup=grade["startup"],
                                calls=[item.get("route") for item in grade["details"]]))
    p.check(final["tick"] >= previous and len(slots) == 1008, "invalid coverage")
    drift = evidence.coherence(roster)
    valid = (not stopped and not final["drift"] and len(roster) == 168 and not drift
             and not any(g["errors"] for _, g in roster)
             and final["tick"]-first["tick"] <= pins.BUDGET*10**9)
    report = dict(plan=pin, close=close, valid=valid, workers=workers, drift=drift, routes=signals,
                  recheck_failure=final["drift"],
                  elapsed_ns=final["tick"]-first["tick"],
                  worker_slots=dict(Counter(row["worker"] for row in slots)),
                  responses=dict(Counter(row["response"] for row in slots)))
    pairs = []
    if valid:
        for row in slots:
            if row["phase"] == "timed":
                row["credit_ns"] = row["ns"]
        report["contrasts"], pairs, report["profiles"] = compare(slots)
        report["processes"] = []
        for mode in p.MODES:
            for arm in p.ARMS:
                group = [w for w in workers if w["phase"] == "timed"
                         and w["mode"] == mode and w["arm"] == arm]
                p.check(len(group) == 12, "process cell")
                report["processes"].append(dict(mode=mode, arm=arm,
                    open_ns=rank([w["open_ns"] for w in group]),
                    max_rss=max(w["rss"] for w in group),
                    elapsed_qps=72*1e9/sum(w["elapsed_ns"] for w in group)))
    return report, slots, pairs


if __name__ == "__main__":
    os.umask(0o077)
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("root", type=Path)
    ap.add_argument("--pin", required=True)
    ap.add_argument("--close")
    ap.add_argument("--out", required=True, type=Path)
    args = ap.parse_args()
    summary, slots, pairs = analyze(args.root, args.pin, args.close)
    args.out.mkdir(mode=0o700)
    export(args.out/"calls.tsv", slots)
    export(args.out/"pairs.tsv", pairs)
    print("report SHA-256", p.save(args.out/"report.json", summary))
    if not summary["valid"]:
        raise SystemExit(2)
