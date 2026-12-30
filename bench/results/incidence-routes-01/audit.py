"""Structural invariants and independent reconstruction of the public summary."""
from collections import Counter
from itertools import groupby

from records import N, ORDER, PAIRS, one, protocol, require, verified


def stats(xs):
    ordered = sorted(xs)
    n = len(ordered)
    result = {"n": n, "sum": sum(ordered)}
    if n:
        for p in (50, 95, 99):
            result["p"+str(p)] = ordered[(p*n - 1)//100]
    return result


def spans(run):
    return [(key, list(group)) for key, group in
            groupby((r for r in run if r["issued"]), lambda r: r["start"])]


def lifecycle(sw, run):
    windows = spans(run)
    workers = sw["segments"]
    require(len(workers) == len(windows) == sw["starts"] > 0, "worker count")
    errors, omitted, end, accum = 0, 0, [], Counter()
    for seq, (w, (start, requests)) in enumerate(zip(workers, windows, strict=True), 1):
        require(w["ready"] and w["closed"] and w["start"] == start == seq
                and w["activation"] == "flags_only" and w["as_limit"] == 12*2**30
                and 0 < w["startup_ns"] <= w["lifetime_ns"], "worker boundary")
        last = requests[-1]
        reason = last["status"] if last["aborted"] else "complete"
        require(w["reason"] == reason and not any(r["aborted"] for r in requests[:-1]),
                "early worker retirement")
        require(seq == len(workers) or reason == "client_timeout", "unplanned recycle")
        m = w["monitor"]
        errors += len(m["errors"])
        omitted += len(m["cuts"])
        accum.update(w["child"])
        if reason == "transport_error":
            require(seq == len(workers) and w["exit"] == last["worker_exit"] == -6
                    and w["guard"] == last["guard"] == "monitor_error"
                    and len(w["allocation_failures"]) == len(m["errors"]) == 1
                    and m["errors"][0]["stage"] == "open" and m["errors"][0]["errno"] == 13,
                    "terminal worker report")
            end.append({"allocation_bytes": w["allocation_failures"], "closed": True,
                        "exit": w["exit"], "fd_cuts": m["cuts"], "guard": w["guard"],
                        "last_position": last["position"], "last_status": last["status"],
                        "reason": reason, "start": seq})
        else:
            require(w["exit"] == -15 and w["guard"] is None and not m["errors"]
                    and not w["allocation_failures"], "expected retirement")
    require(not omitted and sw["outcome"] == ("monitor_error" if end else "complete"),
            "worker stop or descriptor omission")
    require(sw["child"] == {**accum, "rss_peak": workers[-1]["sweep_rss_peak"]}, "child totals")
    require(max(w["scratch_peak"] for w in workers) == sw["scratch_peak"] == 0, "sampled scratch")
    return {
        "starts": len(workers), "startup_ns": stats(w["startup_ns"] for w in workers),
        "terminal": end, "stops": Counter(w["reason"] for w in workers),
        "exits": Counter(str(w["exit"]) for w in workers),
        "live_or_ambiguous_faults": errors, "confirmed_fd_exceptions": omitted,
        "scheduled_stops": 0, "full_fd_scans": sum(w["observations"] for w in workers),
        "client_call_ns": stats(r["call_ns"] for r in run if r["issued"]),
    }


def counts(sw, run):
    issued = [r for r in run if r["issued"]]
    done = [r for r in run if r["status"] == "ok"]
    require(len(run) == sw["written"] == N and sw["torn"] == 0, "sealed length")
    require(run[:len(issued)] == issued and
            (len(issued) == N) == (sw["outcome"] == "complete"), "exposure prefix")
    elapsed = sw["elapsed_ns"]
    require(elapsed >= sum(r["call_ns"] for r in issued) > 0, "sweep interval")
    result = {k: Counter(r[k] for r in run) for k in ("status", "primary", "secondary")}
    result.update(assigned=N, issued=len(issued), completed=len(done), elapsed_ns=elapsed,
                  unknown_delivery=sum(r["delivery_unknown"] for r in run),
                  aborted=sum(r["aborted"] for r in run), startup_timeouts=0,
                  timed_out=sum(result["status"][k] for k in ("timeout","client_timeout")),
                  lifecycle=lifecycle(sw, run), outcome=sw["outcome"], process=sw["child"],
                  restart_count=sw["starts"]-1, scratch_peak=sw["scratch_peak"],
                  completion_fraction=len(done)/N,
                  request_wall_ns=stats(r["wall_ns"] for r in issued))
    for key, n in (("attempted", len(issued)), ("complete", len(done)),
                   ("primary_match", result["primary"]["match"])):
        result[key+"_per_s"] = round(n*10**9/elapsed, 6)
    for subset in ("completed", "primary", "secondary"):
        result[subset+"_latency"] = {
            k: stats(r[k] for r in done if subset == "completed" or r[subset] == "match")
            for k in ("wall_ns", "native_ns")
        }
    return result


def comparison(i, j, runs):
    ordered = list(zip(runs[i], runs[j], strict=True))
    common = [(l, r) for l, r in ordered if verified(l) and verified(r)]
    left = sum(verified(l) for l, _ in ordered) - len(common)
    right = sum(verified(r) for _, r in ordered) - len(common)
    require(all(l["answer"] == r["answer"] and l["rows"] == r["rows"]
                and l.get("blank_nodes", 0) == r.get("blank_nodes", 0) for l,r in common),
            "common within-case agreement")
    return {
        "axis": "arm" if ORDER[i].split(".")[0] == ORDER[j].split(".")[0] else "mode", "left": i, "right": j,
        "assigned": len(ordered), "both_complete": len(common),
        "left_only": left, "right_only": right, "neither": N-left-right-len(common),
        "transitions": Counter(l["status"]+"->"+r["status"] for l,r in ordered),
        "paired_primary": sum(l["primary"] == r["primary"] == "match" for l,r in common),
        "paired_secondary": sum(l["secondary"] == r["secondary"] == "match" for l,r in common),
        "typed_bag_agreements": len(common), "typed_bag_mismatches": 0,
    }


def verify(data):
    campaign, roster, runs, summary = data
    protocol(campaign, roster)
    require(len(campaign["sweeps"]) == len(runs) == len(ORDER), "four sweeps")
    rebuilt = []
    for i, (sw, run) in enumerate(zip(campaign["sweeps"], runs, strict=True)):
        require(len(run) == N, "complete status ledger")
        for ref, r in zip(roster, run, strict=True):
            one(r, ref, i)
        rebuilt.append(counts(sw, run))
    columns = list(zip(*runs, strict=True))
    for group in columns:
        require(len({(r["rows"], r.get("blank_nodes", 0)) for r in group if verified(r)}) <= 1,
                "cross-arm answer class")
    by_axis = [comparison(i,j,runs) for i,j in sorted(PAIRS)]
    expected = {"sweeps": rebuilt, "comparisons": by_axis}
    require(summary == expected, "published aggregate differs")
    return sum(len(x) for x in runs)
