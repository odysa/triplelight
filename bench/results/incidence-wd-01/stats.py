"""All denominators are explicit. Compare only like-for-like clocks and authorities."""
from collections import Counter
from itertools import combinations

import common as c


def distribution(seq):
    values = sorted(seq)
    rec = {"n": len(values), "sum": sum(values)}
    if values:
        rec.update({f"p{p}": values[(p * len(values) + 99) // 100 - 1] for p in (50, 95, 99)})
    return rec


def throughput(count, elapsed):
    return round(1e9 * count / elapsed, 6) if elapsed else None


def latency(rows):
    return {key: distribution(r[key] for r in rows if r.get(key) is not None)
            for key in ("native_ns", "wall_ns")}


def sweep(data, rows):
    issued = [r for r in rows if r["issued"]]
    completed = [r for r in rows if r["status"] == "ok"]
    primary = [r for r in completed if r["primary"] == "match"]
    secondary = [r for r in completed if r["secondary"] == "match"]
    elapsed = data["elapsed_ns"]
    counts = {name: Counter(r[name] for r in rows) for name in ("status", "primary", "secondary")}
    return dict(**counts, assigned=len(rows), issued=len(issued), completed=len(completed),
                unknown_delivery=sum(r["delivery_unknown"] for r in rows),
                aborted=sum(r["aborted"] for r in rows),
                timed_out=sum(r["status"] in ("timeout", "client_timeout") for r in rows),
                startup_timeouts=counts["status"]["startup_timeout"],
                completion_fraction=len(completed) / len(rows), elapsed_ns=elapsed,
                attempted_per_s=throughput(len(issued), elapsed),
                complete_per_s=throughput(len(completed), elapsed),
                primary_match_per_s=throughput(len(primary), elapsed),
                request_wall_ns=distribution(r["wall_ns"] for r in issued),
                completed_latency=latency(completed), primary_latency=latency(primary),
                secondary_latency=latency(secondary), outcome=data["outcome"],
                restart_count=max(0, data["starts"] - 1), process=data["child"],
                scratch_peak=data["scratch_peak"])


def contrasts(jobs):
    # Order by the experimental factor, never by start time.
    axes = {"layout": ("v5", "seg"), "page": c.PAGES, "mode": tuple(c.BIN)}
    for a, b in combinations(jobs, 2):
        different = [key for key in axes if a[key] != b[key]]
        if len(different) != 1:
            continue
        axis, = different
        left, right = sorted((a, b), key=lambda j: axes[axis].index(j[axis]))
        yield axis, left["index"], right["index"]


def paired_clock(pairs, key):
    a, b = [r[key] for r, _ in pairs], [s[key] for _, s in pairs]
    ratios = [x / y for x, y in zip(a, b, strict=True) if x > 0 and y > 0]
    return dict(left=distribution(a), right=distribution(b),
                right_faster=sum(x > y for x, y in zip(a, b, strict=True)),
                right_slower=sum(x < y for x, y in zip(a, b, strict=True)),
                ties=sum(x == y for x, y in zip(a, b, strict=True)),
                strict_gain_1p5=sum(2*x > 3*y > 0 for x, y in zip(a, b, strict=True)),
                strict_loss_1p5=sum(2*y > 3*x > 0 for x, y in zip(a, b, strict=True)),
                ratio_of_sums=sum(a)/sum(b) if sum(a) > 0 and sum(b) > 0 else None,
                left_over_right=distribution(ratios))


def compare(axis, i, j, runs, sweeps):
    pairs = list(zip(runs[i], runs[j], strict=True))
    both = [(l, r) for l, r in pairs if l["status"] == r["status"] == "ok"]
    agree = [(l, r) for l, r in both if l["answer"] == r["answer"]]
    left_ok = sum(l["status"] == "ok" for l, _ in pairs)
    right_ok = sum(r["status"] == "ok" for _, r in pairs)
    data = dict(axis=axis, left=i, right=j, assigned=len(pairs), both_complete=len(both),
                left_only=left_ok - len(both), right_only=right_ok - len(both),
                neither=len(pairs) - left_ok - right_ok + len(both),
                typed_bag_agreements=len(agree), typed_bag_mismatches=len(both) - len(agree),
                transitions=Counter(l["status"] + "->" + r["status"] for l, r in pairs),
                paired_primary=sum(l["primary"] == r["primary"] == "match" for l, r in agree),
                paired_secondary=sum(l["secondary"] == r["secondary"] == "match" for l, r in agree))
    if axis != "mode" and all(sweeps[idx]["outcome"] == "complete" for idx in (i, j)):
        subset = [(l, r) for l, r in agree if l["primary"] == r["primary"] == "match"]
        data["paired_primary_latency"] = {k: paired_clock(subset, k) for k in ("wall_ns", "native_ns")}
    return data


def aggregate(meta, runs):
    records = meta["sweeps"]
    return dict(
        sweeps=[sweep(record, rows) for record, rows in zip(records, runs, strict=True)],
        comparisons=[compare(axis, i, j, runs, records) for axis, i, j in contrasts(meta["design"]["jobs"])],
    )
