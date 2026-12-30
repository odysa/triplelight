"""Public tables for the four sweeps. Missing clocks are always explicit."""
from collections import Counter
import csv
from io import StringIO

from audit import spans, stats
from records import CLOCKS, N, ORDER, PAIRS, STATUSES, require, verified


def tsv(rows):
    it = iter(rows)
    first = next(it)
    header = list(first)
    buf = StringIO(newline="")
    out = csv.writer(buf, delimiter="\t", lineterminator="\n")
    out.writerow(header)
    for item in (first, *it):
        require(list(item) == header, "schema drift")
        out.writerow("NA" if v is None else v for v in item.values())
    return buf.getvalue().encode("ascii")


def ratio(n,d):
    return f"{n/d:.6f}" if d else None


def histogram(values, prefix=""):
    result = stats(values)
    return {prefix+k: result.get(k) for k in ("n","sum","p50","p95","p99")}


def status_matrix(roster, runs):
    for ref, *column in zip(roster, *runs, strict=True):
        yield dict(position=ref["position"], case=ref["case"], reference=ref["authority"],
                   **{name:r["status"] for name,r in zip(ORDER,column,strict=True)})


def coverage(campaign, runs):
    for name, sw, run in zip(ORDER, campaign["sweeps"], runs, strict=True):
        sec = sw["elapsed_ns"]
        hist = Counter(r["status"] for r in run)
        n = sum(x["issued"] for x in run)
        match = sum(verified(r) for r in run)
        v3 = sum(r["primary"] == "match" for r in run)
        hdt = sum(r["secondary"] == "match" for r in run)
        require(match == hist["ok"] == v3+hdt and N == n+hist["unissued"], "grades")
        yield dict(arm=name, outcome=sw["outcome"], assigned=len(run), issued=n,
                   failed_attempts=n-match, verified=match, v3=v3, hdt=hdt,
                   **{status:hist[status] for status in STATUSES if status != "ok"},
                   elapsed_ns=sec, attempted_per_s=ratio(n*10**9,sec),
                   verified_per_s=ratio(match*10**9,sec), v3_per_s=ratio(v3*10**9,sec),
                   verified_per_assigned=ratio(match,N), verified_per_issued=ratio(match,n),
                   aborted=sum(x["aborted"] for x in run),
                   unknown_delivery=sum(r["delivery_unknown"] for r in run),
                   mismatch=sum("mismatch" in (r["primary"],r["secondary"]) for r in run),
                   unverified=hist["ok"]-match)


def authority(roster, runs):
    for origin in ("v3","hdt","hdt_refusal","none"):
        for arm,run in zip(ORDER,runs,strict=True):
            sample = [r for r,ref in zip(run,roster,strict=True) if ref["authority"] == origin]
            freq = Counter(r["status"] for r in sample)
            yield dict(arm=arm, authority=origin, assigned=len(sample),
                       issued=len(sample)-freq["unissued"],
                       verified=sum(verified(r) for r in sample),
                       **{key:freq[key] for key in STATUSES})


def latency(runs):
    for name, run in zip(ORDER,runs,strict=True):
        groups = {"issued":[r for r in run if r["issued"]],
                  "verified":[r for r in run if verified(r)],
                  "v3":[r for r in run if r["primary"] == "match"],
                  "hdt":[r for r in run if r["secondary"] == "match"],
                  "failed":[r for r in run if r["issued"] and not verified(r)]}
        for status in STATUSES[1:]:
            groups[status] = [r for r in run if r["status"] == status]
        for subset, group in groups.items():
            for clock in CLOCKS:
                values = [r[clock] for r in group if r.get(clock) is not None]
                h = histogram(values)
                if not values:
                    h["sum"] = None
                yield dict(arm=name, subset=subset, clock=clock, positions=len(group),
                           missing=len(group)-len(values), **h)


def resources(campaign, runs):
    for arm, sw, run in zip(ORDER,campaign["sweeps"],runs,strict=True):
        workers = sw["segments"]
        calls = sum(r["call_ns"] for r in run if r["issued"])
        observed = [r["memory"] for r in run if r["memory"]]
        observed.extend(w[k] for w in workers for k in ("ready_memory","last_memory") if w[k])
        yield dict(arm=arm, starts=len(workers), restarts=len(workers)-1,
                   startup_ns=sum(w["startup_ns"] for w in workers), sum_call_ns=calls,
                   sweep_outside_calls_ns=sw["elapsed_ns"]-calls, **sw["child"],
                   snapshots=len(observed),
                   **{k:max(m[k] for m in observed) for k in
                      ("rss_bytes","hwm_bytes","anon_bytes","file_bytes","as_bytes","as_peak_bytes")},
                   scratch_high_bytes=sw["scratch_peak"],
                   monitor_ticks=sum(w["monitor"]["ticks"] for w in workers),
                   full_fd_scans=sum(w["observations"] for w in workers),
                   errors=sum(len(w["monitor"]["errors"]) for w in workers),
                   cuts=sum(len(w["monitor"]["cuts"]) for w in workers),
                   exits_sigterm=sum(w["exit"] == -15 for w in workers),
                   exits_sigabrt=sum(w["exit"] == -6 for w in workers))


def residency(campaign):
    d = campaign["design"]
    sizes = dict(d["images"]["seg"]["bytes"], TLNODE01=d["treatment"]["node"]["bytes"],
                 TLSEGP02=d["treatment"]["page"]["bytes"])
    for name, sw in zip(ORDER,campaign["sweeps"],strict=True):
        p = sw["before"]["page_bytes"]
        require(p == sw["after"]["page_bytes"] == 4096, "page size")
        for k,n in sorted(sizes.items()):
            start,end = (sw[point]["seg"][k] for point in ("before","after"))
            require(start["pages"] == end["pages"] == (n+p-1)//p
                    and 0 <= start["resident"] <= start["pages"]
                    and 0 <= end["resident"] <= end["pages"], "cache census")
            yield dict(arm=name, file=k, bytes=n, page_bytes=p, pages=start["pages"],
                       before_resident=start["resident"], after_resident=end["resident"])


def worker_tables(campaign, runs):
    for arm,sw,run in zip(ORDER,campaign["sweeps"],runs,strict=True):
        for w, (start,rows) in zip(sw["segments"],spans(run),strict=True):
            last = rows[-1]
            samples = [w["ready_memory"]] + [r["memory"] for r in rows[:-1] if r["memory"]]
            problem = w["monitor"]["errors"]
            yield dict(arm=arm, worker=start, first=rows[0]["position"], last=last["position"],
                       last_case=last["case"], last_status=last["status"], retirement=w["reason"],
                       exit=w["exit"], guard=w["guard"], startup_ns=w["startup_ns"],
                       lifetime_ns=w["lifetime_ns"], activation=w["activation"],
                       allocation_request_bytes=next(iter(w["allocation_failures"]),None),
                       last_pre_request_as_bytes=samples[-1]["as_bytes"],
                       pre_request_to_cap_bytes=w["as_limit"]-samples[-1]["as_bytes"],
                       error_stage=problem[0]["stage"] if problem else None,
                       errno=problem[0]["errno"] if problem else None,
                       fd_scans=w["observations"], monitor_ticks=w["monitor"]["ticks"])


def refusals(runs):
    for name,run in zip(ORDER,runs,strict=True):
        rejected = [r for r in run if r["status"] == "oversized_rows"]
        reported = [r["reported_rows"] for r in rejected if r["reported_rows"] is not None]
        yield dict(arm=name, row_refusals=len(rejected), reported=len(reported),
                   reported_min=min(reported,default=None), reported_max=max(reported,default=None),
                   threshold_only=sum("minimum_rows" in r for r in rejected),
                   min_byte_witnesses=sum("minimum_bytes" in r for r in run),
                   http_503=sum(r.get("http_status") == 503 for r in run),
                   wire_ok_unsupported=sum(r["wire_status"] == "ok" and not verified(r) for r in run))


def sweep_tables(campaign, roster, runs):
    return {
        "status.tsv":tsv(status_matrix(roster,runs)),
        "coverage.tsv":tsv(coverage(campaign,runs)),
        "authority.tsv":tsv(authority(roster,runs)),
        "latency.tsv":tsv(latency(runs)),
        "resources.tsv":tsv(resources(campaign,runs)),
        "residency.tsv":tsv(residency(campaign)),
        "workers.tsv":tsv(worker_tables(campaign,runs)),
        "refusals.tsv":tsv(refusals(runs)),
    }
