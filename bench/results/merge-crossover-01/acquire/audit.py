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


def factorial(cells):
    """A is the prior choice, B the target choice. Slower means a ratio above 1."""
    oo, of, ff, fo = (cells[key] for key in ("OO", "OF", "FF", "FO"))
    return dict(prior_if_off=fo/oo, prior_if_fence=ff/of,
                current_after_off=of/oo, current_after_fence=ff/fo,
                prior=math.sqrt(fo*ff/(oo*of)), current=math.sqrt(of*ff/(oo*fo)),
                interaction=(ff*oo)/(fo*of), diagonal=ff/oo)


def summarize(values):
    p.check(len(values) == p.BLOCKS and all(x > 0 for x in values), "incomplete support")
    means = [geometric_mean(values[i:i+4]) for i in range(0, p.BLOCKS, 4)]
    omit = [geometric_mean(means[:i]+means[i+1:]) for i in range(4)]
    return dict(n=len(values), ratio=geometric_mean(values), median=median(values),
                losses=sum(v > 1 for v in values), ties=values.count(1),
                best=min(values), worst=max(values), cycles=means, omit_cycle=omit)


def compare(slots):
    obs = {(r["panel"], r["role"], r["arm"], r["block"]): r["credit_ns"]
           for r in slots if r["phase"] == "timed"}
    p.check(len(obs) == 768 and all(type(v) is int and v > 0 for v in obs.values()),
            "timing support")
    contrasts, pairs, profiles, values = [], [], [], {}
    for panel in p.PANELS:
        metrics = {item["role"]: [item["role"]] for item in p.runs(panel, "OO")}
        if panel != "fresh":
            metrics["prior_target"] = ["prior", "target"]
        for measure, roles in metrics.items():
            by_block = []
            for b in range(p.BLOCKS):
                cells = {arm: sum(obs[panel, r, arm, b] for r in roles) for arm in p.ARMS}
                effects = factorial(cells)
                pairs.append(dict(panel=panel, measure=measure, block=b, **cells, **effects))
                by_block.append((cells, effects))
            pooled = factorial({arm: sum(c[arm] for c, _ in by_block) for arm in p.ARMS})
            for effect in pooled:
                series = [e[effect] for _, e in by_block]
                values[panel, measure, effect] = series
                contrasts.append(dict(panel=panel, measure=measure, effect=effect,
                                      pooled=pooled[effect], **summarize(series)))
            for arm in p.ARMS:
                ns = [c[arm] for c, _ in by_block]
                profiles.append(dict(panel=panel, measure=measure, arm=arm, n=len(ns),
                                     service_qps=len(ns)*len(roles)*1e9/sum(ns), **rank(ns)))
    controls = []
    for panel, measure in (("bypass", "target"), ("fresh", "target"),
                           ("prewarm", "target"), ("active", "repeat")):
        for effect in ("prior", "current"):
            ratios = [a/b for a, b in zip(values["active", "target", effect],
                                          values[panel, measure, effect], strict=True)]
            controls.append(dict(denominator=[panel, measure], effect=effect,
                                 by_block=ratios, **summarize(ratios)))
    return contrasts, pairs, profiles, controls


def append_slots(rows, job, status, grade=None):
    for i, item in enumerate(job["turns"]):
        data = grade["details"][i] if grade else {}
        route = data.get("route")
        cache = route["cache"][2] if route else [""]*5
        rows.append(dict(slot=job["slot"], phase=job["phase"], panel=job["panel"],
                         cache_mb=job["cache_mb"],
                         arm=job["arm"], block=job["block"], pos=i, **item,
                         worker=status, response=data.get("status", "unissued"),
                         ns=data.get("ns", ""), credit_ns="", wall_ns=data.get("wall_ns", ""),
                         body=data.get("body", ""), bag=data.get("bag", ""),
                         ordered=data.get("ordered", ""), route=route["route"] if route else "",
                         pso_hits=cache[0], pso_misses=cache[1], pso_reads=cache[2],
                         pso_bytes=cache[3], pso_evictions=cache[4]))


def diagnostic_pairs(slots):
    # Preserve both runs separately. Never average them into timing.
    records = []
    for phase in ("before", "after"):
        for panel in p.PANELS:
            for role in (r["role"] for r in p.runs(panel, "OO")):
                group = {r["arm"]: r for r in slots if r["phase"] == phase
                         and r["panel"] == panel and r["role"] == role}
                p.check(set(group) == set(p.ARMS), "missing counter cell")
                for key in ("pso_hits", "pso_misses", "pso_reads", "pso_bytes", "pso_evictions"):
                    records.append(dict(phase=phase, panel=panel, role=role, metric=key,
                                        cache_mb=group["OO"]["cache_mb"],
                                        **{arm: group[arm][key] for arm in p.ARMS}))
    return records


def analyze(root, pin, close):
    reg = p.read(root/"plan.json", pin)
    pins.verify(reg)
    primary = reg["study"] == "primary"
    slots, roster, workers, signals = [], [], [], []
    if not close:
        for job in reg["jobs"]:
            dest = evidence.folder(root, job)
            if (dest/"worker.json").exists() and (dest/"stderr").exists():
                receipt = p.read(dest/"worker.json")
                grade = evidence.inspect(reg, job, receipt, (dest/"stderr").read_bytes())
                append_slots(slots, job, "unsealed", grade)
            else:
                append_slots(slots, job, "unsealed_unknown")
        return dict(valid=False, reason="no close pin", plan=pin,
                    study=reg["study"], cache_mb=reg["limits"]["cache_mb"]), slots, []
    final = p.read(root/"close.json", close)
    first = p.read(root/"begin.json", final["begin"])
    p.check(type(first["tick"]) is int and type(final["tick"]) is int
            and 0 < first["tick"] < final["tick"], "invalid session clock")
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
        p.check(body == p.wire(entry) and type(entry["slot"]) is int and entry["slot"] == job["slot"],
                "index order")
        p.check(set(entry) in ({"slot", "blocked"}, {"slot", "receipt", "errors"}), "index format")
        if "blocked" in entry:
            status = entry["blocked"]
            p.check(status in ("worker failure", "session limit") and
                    (not stopped or status == stopped), "unknown stop reason")
            if not stopped and status == "worker failure":
                p.check(any(g["errors"] for _, g in roster) or evidence.coherence(roster),
                        "false worker stop")
            stopped = status
            append_slots(slots, job, status)
            workers.append(entry)
            continue
        p.check(not stopped and not (roster and roster[-1][1]["errors"])
                and not evidence.coherence(roster), "work after stop")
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
                            panel=job["panel"], arm=job["arm"], block=job["block"],
                            user_us=receipt.get("user_us"), kernel_us=receipt.get("kernel_us"),
                            open_ns=receipt["ready_ns"]-receipt["start"],
                            elapsed_ns=receipt["end"]-receipt["start"]))
        if job["trace"]:
            signals.append(dict(slot=job["slot"], phase=job["phase"],
                                panel=job["panel"], arm=job["arm"],
                                calls=[item.get("route") for item in grade["details"]]))
    p.check(final["tick"] >= previous and len(slots) == (864 if primary else 96), "invalid coverage")
    drift = evidence.coherence(roster)
    valid = (not stopped and final["drift"] is None and len(roster) == (288 if primary else 32) and not drift
             and not any(g["errors"] for _, g in roster)
             and final["tick"]-first["tick"] <= pins.BUDGET*10**9)
    report = dict(plan=pin, close=close, valid=valid, workers=workers, drift=drift, routes=signals,
                  study=reg["study"], cache_mb=reg["limits"]["cache_mb"],
                  recheck_failure=final["drift"],
                  elapsed_ns=final["tick"]-first["tick"],
                  worker_slots=dict(Counter(row["worker"] for row in slots)),
                  responses=dict(Counter(row["response"] for row in slots)))
    pairs = []
    if valid:
        report["diagnostics"] = diagnostic_pairs(slots)
    if valid and primary:
        for row in slots:
            if row["phase"] == "timed":
                row["credit_ns"] = row["ns"]
        report["contrasts"], pairs, report["profiles"], report["controls"] = compare(slots)
        report["processes"] = []
        for panel in p.PANELS:
            for arm in p.ARMS:
                group = [w for w in workers if w["phase"] == "timed"
                         and w["panel"] == panel and w["arm"] == arm]
                p.check(len(group) == p.BLOCKS, "process cell")
                report["processes"].append(dict(panel=panel, arm=arm,
                    open_ns=rank([w["open_ns"] for w in group]),
                    max_rss=max(w["rss"] for w in group),
                    elapsed_qps=len(group)*len(p.runs(panel, arm))*1e9/sum(w["elapsed_ns"] for w in group)))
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
    export(args.out/"diagnostics.tsv", summary.get("diagnostics", []))
    print("report SHA-256", p.save(args.out/"report.json", summary))
    if not summary["valid"]:
        raise SystemExit(2)
