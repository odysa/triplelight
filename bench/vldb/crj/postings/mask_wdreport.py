"""Compare the registered WD2 replay panel to its precomputed bounds and reference bags."""
import argparse
from collections import Counter
import json
from pathlib import Path

from . import chunk_capture, chunk_dispatch, mask_capture, mask_envelope
from .mask_dispatch import ARMS, DIRECTORY, MEMORY, USAGE, keys, linked, registered
from .sign_report import is_count


def usage(process):
    if (set(process) != {"platform", "workers", *USAGE} or process["platform"] not in ("darwin", "linux")
            or not all(is_count(process[k]) for k in ("workers", *USAGE)) or process["workers"] != 1
            or not process["ru_maxrss"]):
        raise ValueError("invalid process counters")
    return dict(**process, max_rss_bytes=process["ru_maxrss"]*(1024 if process["platform"] == "linux" else 1))


def measure(arm, row, previous, bounds):
    """Reconstruct the selected score without trusting the current worker's answer counts."""
    ref = previous["linked"]
    d, n = ref["pairs"], ref["rows"]
    f, p = ref["marked_labels"], ref["marked_rows"]
    best = ref["best"]
    if arm == "stride":
        return chunk_dispatch.measure(row, f, p)
    flip = 2*(f+3*p) > d+3*n
    stage = row["replay"]
    fields = {*chunk_dispatch.MARK, *chunk_dispatch.INDEX, *chunk_dispatch.WEIGHT}
    if (set(stage) != fields | {"complement"} or not all(is_count(stage[k]) for k in fields)
            or stage["complement"] is not flip or stage["retained_rows"] != p
            or stage["marked_rows"] != (n-p if flip else p) or stage["marked_labels"] != (d-f if flip else f)):
        raise ValueError("sign or mark count differs from comparator")
    k, no, yes, reads, scans = (stage[key] for key in chunk_dispatch.WEIGHT)
    observed, selected, words = (stage[key] for key in chunk_dispatch.INDEX)
    j = k-selected if flip else selected
    if (k > d or observed != k or words != k//32 or selected > k
            or not j <= yes <= p-(f-j) or not 0 <= j <= f
            or not k-j <= no <= n-p-(d-f-k+j) or not 0 <= k-j <= d-f
            or reads > k-words-(k+31)//32 or scans > words):
        raise ValueError("infeasible hidden-label ledger")
    if k < d and (k % 32 != 31 or scans or arm == "mask-certified" or (arm != "mask-eager" and reads)):
        raise ValueError("impossible prefix exit")
    if (2*(j+3*yes) <= d+3*n if flip else 2*(k-j+3*no) < d+3*n):
        raise ValueError("chosen sign does not cover the extreme completion")
    if arm in ("mask-certified", "mask-prefix") and (2*reads > d-d//32-(d+31)//32 or reads > min(f, d-f)):
        raise ValueError("more probes than the smaller class")
    cost = best+reads+scans+3*words
    if 565*cost > 679*best:
        raise ValueError("charged bound failed")
    if arm == "mask-eager" and (cost > bounds["costs_only_upper"] or cost > bounds["previous_probe_upper"]
                                or scans or reads > bounds["eager_limit"] or k > bounds["latest_prefix"]):
        raise ValueError("eager run exceeded the registered certificate")
    return dict(total=cost, best=best, weights=reads, weight_chunks=scans)


def verify(ledger):
    ref = linked.read_ledger(chunk_capture.DIRECTORY / "wdbench.jsonl")
    previous = chunk_dispatch.verify(ref)["modeled"]
    envelope = mask_envelope.report()["cases"]
    controls = [r for r in ref["runs"] if r["arm"] == "stride"]
    fields = {"v", "plan_sha256", "worker_sha256", "revision", "logs", "processes", "runs"}
    if (set(ledger) != fields or not is_count(ledger["v"]) or ledger["v"] != 1
            or ledger["plan_sha256"] != registered() or ledger["revision"] != mask_capture.REVISION
            or not linked.signature(ledger["worker_sha256"])
            or set(ledger["logs"]) != {f"{s}-{MEMORY}" for s in ARMS.values()}
            or not all(isinstance(v, list) and len(v) == 2 and all(map(linked.signature, v))
                       for v in ledger["logs"].values()) or set(ledger["processes"]) != set(ARMS)):
        raise ValueError("unregistered worker, log or process metadata")
    physical = {arm: usage(ledger["processes"][arm]) for arm in ARMS}
    expected = ((arm, i, key, base) for arm in ARMS
                for i, (key, base) in enumerate(zip(keys(), controls, strict=True), 1))
    work, stages, memory, cases, seen, failures = {}, {}, {}, {}, {}, []
    replay = ("indexed_labels", "selected_labels", "index_words", "marked_labels", "marked_rows")
    measured = ("events", "edges", "seeks", "rows", "pairs")
    charges = ("admitted_bytes", "materialized_bytes", "materialized_rows", "unwound_bytes",
               "refused_bytes", "spill_bytes", "aborted_spill_bytes")
    repeats = 0
    for row, (arm, request, key, base) in zip(ledger["runs"], expected, strict=True):
        if (set(row) != set(base) or row["id"] != key or key != base["id"] or row["arm"] != arm
                or not is_count(row["memory_mib"]) or row["memory_mib"] != MEMORY
                or not is_count(row["start"]) or row["start"] != 1):
            raise ValueError("missing request or worker restart")
        linked.validate(row["memory"], request, MEMORY)
        if row["status"] != "ok":
            failures.append(dict(arm=arm, request=request, status=row["status"], id=key))
            continue
        if (row["typed"] != base["typed"] or not is_count(row["typed"][0])
                or row["ordered_raw"] != base["ordered_raw"] or row["demand_sha256"] != base["demand_sha256"]
                or row["reason"] != base["reason"] or row["fallback"] is not False
                or row["counters"] != base["counters"] or not all(map(is_count, row["counters"].values()))
                or row["memory"] != base["memory"] or arm == "stride" and row["replay"] != base["replay"]):
            raise ValueError("typed bag, order, work or reservation changed")
        stats = measure(arm, row, previous[key], envelope[key])
        if row["replay"] != seen.setdefault((arm, key), row["replay"]):
            raise ValueError("sentinel replay changed")
        if request > len(previous):
            repeats += 1
            continue
        model = work.setdefault(arm, Counter())
        model.update({k: stats[k] for k in ("best", "total")})
        counts = stages.setdefault(arm, Counter())
        counts.update({k: row["counters"][k] for k in measured})
        counts.update({k: row["replay"][k] for k in replay})
        counts.update({k: stats[k] for k in ("weights", "weight_chunks")})
        ledger_cost = memory.setdefault(arm, Counter())
        ledger_cost.update({k: row["memory"][k] for k in charges})
        ledger_cost["peak_reserved_bytes"] = max(ledger_cost["peak_reserved_bytes"], row["memory"]["peak_reserved_bytes"])
        cases.setdefault(key, {})[arm] = stats["total"]
    attempts = len(ledger["runs"])
    summary = dict(attempts=attempts, verified=attempts-len(failures), failures=failures, sentinels=repeats,
                   worker_lifetime=physical)
    if failures:
        return summary
    return dict(**summary, logical_accesses=work, observed_replay=stages, reservations=memory, per_case=cases)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs", type=Path, nargs="?", default=DIRECTORY / "wdbench.jsonl")
    args = parser.parse_args()
    print(json.dumps(verify(linked.read_ledger(args.runs)), sort_keys=True, indent=2))
