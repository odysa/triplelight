"""Offline reductions from wal74.py (132–197) and endpoints.py (30–62).

Function bodies are unchanged except for making the receipt import local.
See the package README for the original source digests and scope.
"""
from statistics import median

from . import lifecycle_receipt as receipt

ACTIVE = ("wal", "compact")
COUNTS = ("attempts", *receipt.COUNTS)
STEPS = ("build", *receipt.STAGES)
same = receipt.same


def reduce(report, review, execution, minimum):
    """Require the verified lifecycle, the official process gate and no successful late reads."""
    reasons = []
    if execution["watchdog"] or execution["rc"] != 0:
        reasons.append("collector failed or watchdog expired")
    if not report["qualified"] or not review["qualified"]:
        reasons.append("unqualified lifecycle")
    if not review["p99_eligible"]:
        reasons.append("official all-process overlap gate failed")
    processes = []
    nblocks = report["settings"]["blocks"]
    same(report["order"],"ABBA"*nblocks,"block order")
    same(len(report["trials"]),4*nblocks,"trial count")
    same(review["min_completed"],minimum,"coverage threshold")
    for t in report["trials"]:
        i = t["index"]
        if t["status"]!="Completed":
            reasons.append(f"trial {i}: {t['status']}")
        for name in receipt.STAGES:
            s = t["stages"].get(name)
            row = dict(index=i,block=i//4,label=t["label"],stage=name,
                       status=s["status"] if s else "not_started")
            processes.append(row)
            if not s:
                reasons.append(f"{i} {name}: missing stage")
                continue
            w = s["windows"]
            late = sum(e["kind"]=="read" and e["status"]=="Completed" and
                       e["end_ns"]-e["start_ns"]>report["settings"]["query_ms"]*10**6 for e in s["samples"])
            row.update(late=late, windows={k:w[k] for k in ("foreground","audit","background","baseline",
                       "overlap","concurrent_without_overlap","post")})
            if late or s["status"]!="Completed" or any(x["Completed"]!=x["attempts"] for x in w.values()):
                reasons.append(f"{i} {name}: late or unsuccessful calls")
            if name in ACTIVE:
                row["coverage"] = min(w[k]["Completed"] for k in ("baseline","overlap"))
                if row["coverage"] < minimum:
                    reasons.append(f"{i} {name}: coverage {row['coverage']} below {minimum}")
    summary = dict(qualified=report["qualified"], eligible=not reasons, reasons=reasons,
                   minimum=minimum, processes=processes, outcomes=report["outcomes"],
                   elapsed_s=execution["elapsed_ns"]/1e9, comparisons=None)
    if reasons:
        return summary
    # Do not combine timings across stores. Normalize each overlapping window
    # against this process's own baseline. Within each block use both A's and B's.
    comparisons = {}
    for name in ACTIVE:
        for percentile in ("p95_ms","p99_ms"):
            local = {}
            for row in processes:
                if row["stage"]==name:
                    w = row["windows"]
                    local[row["index"]] = w["overlap"][percentile]/w["baseline"][percentile]
            means = []
            for block in range(nblocks):
                ratios = [local[4*block+j] for j in range(4)]
                a,b = median([ratios[0],ratios[3]]),median(ratios[1:3])
                means.append(dict(block=block,A=a,B=b,B_over_A=b/a))
            if percentile=="p99_ms":
                for label in "AB":
                    values = [local[i] for i,k in enumerate(report["order"]) if k==label]
                    same(review["paired_p99_ratio"][label][name],dict(by_process=values,median=median(values)),
                         "paired p99 replay mismatch")
            comparisons[name+"_"+percentile[:-3]]=dict(process_ratios=[local[i] for i in range(4*nblocks)],
                       blocks=means, median_block_B_over_A=median(x["B_over_A"] for x in means))
    summary["comparisons"]=comparisons
    return summary


def footprint(checkpoint):
    if checkpoint is None:
        return None
    files = checkpoint["files"]
    bases = {base: sum(size for path, size in files.items() if path.startswith(base + "/"))
             for base in ("base-0", "base-1") if base + "/MANIFEST" in files}
    return dict(logical_bytes=checkpoint["logical_bytes"], allocated_bytes=checkpoint["allocated_bytes"],
                bases_logical_bytes=bases, wal_logical_bytes=files.get("wal.log"), wal_allocated_bytes=None)


def stage_row(stage, query_ms):
    if stage is None:
        return dict(status="not_started", windows=None)
    samples = stage["samples"]
    clocks = [s["end_ns"] - s["start_ns"] for s in samples if s["kind"] == "write"]
    windows = {name: {k: row[k] for k in COUNTS} for name, row in stage["windows"].items()
               if name in ("baseline", "overlap", "concurrent_without_overlap", "background",
                           "audit", "foreground")}
    return dict(status=stage["status"], worker_calls_ns=sum(clocks) if clocks else None,
                late_completed=sum(s["kind"] == "read" and s["status"] == "Completed" and
                                   s["end_ns"] - s["start_ns"] > query_ms * 10**6 for s in samples),
                windows=windows)


def slot(index, label, trial=None, query_ms=None):
    item = dict(index=index, label=label, trial_status="unverified", build_sampled_peak_allocated_bytes=None,
                endpoints={key: None for key in STEPS}, stages=None)
    if trial is not None:
        item.update(trial_status=trial["status"],
                    build_sampled_peak_allocated_bytes=trial["build"]["peak_sampled_allocated_bytes"],
                    endpoints={key: footprint(trial["space"].get(key)) for key in STEPS},
                    stages={key: stage_row(trial["stages"].get(key), query_ms) for key in receipt.STAGES})
    return item
