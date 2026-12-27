"""Deterministic aggregate from an audited timing projection. No traces or raw answers."""
from collections import Counter
from decimal import Decimal, localcontext
from fractions import Fraction
from math import prod
from statistics import median

from lx_schema import BLOCKS, CACHES, CASES, MODES, POLICIES, check_panel

PAIRS = tuple(("baseline", p) for p in POLICIES[1:]) + (("heuristic", "meeting"),)


def rounded(x):
    if x is None:
        return None
    with localcontext() as ctx:
        ctx.prec = 80
        if isinstance(x, Fraction):
            x = Decimal(x.numerator) / Decimal(x.denominator)
        return format(x, ".9f")


def geom(ratios):
    # Keep the product exact before taking the root.
    with localcontext() as ctx:
        ctx.prec = 80
        v = prod(ratios)
        return (Decimal(v.numerator) / Decimal(v.denominator)) ** (Decimal(1) / len(ratios))


def distribution(values):
    a = sorted(values)
    n = len(a)
    ranks = {f"p{k}_ns": a[(n * k - 1) // 100] if n else None for k in (50, 95, 99)}
    return dict(n=n, sum_ns=sum(a), zero=a.count(0), **ranks)


def verified(row):
    return row["reference"] == "match"


def primary(row):
    return row[row["mode"] + "_ns"]


def coverage(rows):
    return dict(attempted=len(rows), verified=sum(map(verified, rows)),
                statuses=Counter(r["status"] for r in rows),
                reference=Counter(r["reference"] for r in rows))


def rate(n, elapsed):
    return rounded(Fraction(n * 10**9, elapsed))


def service(s):
    rows, workers, elapsed = s["samples"], s["workers"], s["elapsed_ns"]
    tally = coverage(rows)
    peak = max([w[stage]["peak_bytes"] for w in workers for stage in ("ready", "final")]
               + [r["cgroup"]["peak_bytes"] for r in rows])
    before, after = sum(s["before"]), sum(s["after"])
    wall = sum(r["wall_ns"] for r in rows)
    return dict(**tally, block=s["block"], slot=s["slot"], position=s["position"], rc=s["rc"],
                elapsed_ns=elapsed, wall_ns=wall, outside_exchange_ns=elapsed - wall,
                verified_qps=rate(tally["verified"], elapsed), restarts=len(workers) - 1,
                termination=Counter(w["reason"] for w in workers), max_worker_peak_bytes=peak,
                resident_before_pages=before, resident_after_pages=after, gap_ns=s["gap_ns"],
                pressure_events=sum(w["final"]["max_events"] for w in workers),
                oom_kills=sum(w["final"]["oom_kill"] for w in workers))


def arm(group, common):
    stats = [service(s) for s in group]
    rows = [r for s in group for r in s["samples"]]
    durations = [primary(r) for r in rows if verified(r)]
    elapsed = sum(s["elapsed_ns"] for s in group)
    queries = {}
    for case in CASES:
        query = [r for r in rows if r["case"] == case]
        queries[case] = dict(**coverage(query),
                             verified_primary=distribution(primary(r) for r in query if verified(r)))
    return dict(**coverage(rows), by_block=stats, by_query=queries, elapsed_ns=elapsed,
                verified_qps=rate(len(durations), elapsed),
                max_worker_peak_bytes=max(s["max_worker_peak_bytes"] for s in stats),
                restarts=sum(s["restarts"] for s in stats),
                # All status-ok is descriptive only. Wrong results never qualify for comparisons.
                status_ok_primary=distribution(primary(r) for r in rows if r["status"] == "ok"),
                verified_primary=distribution(durations),
                common_primary=distribution(primary(r) for r in rows if r["case"] in common))


def pair_counts(a, b, grades=None):
    pairs = list(zip(a, b, strict=True))
    both = sum(verified(x) and verified(y) for x, y in pairs)
    outcome = dict(attempted=len(pairs), both_verified=both,
                   left_only=sum(verified(x) for x in a) - both,
                   right_only=sum(verified(y) for y in b) - both,
                   neither=sum(not verified(x) and not verified(y) for x, y in pairs),
                   status_pairs=Counter(x["status"] + "/" + y["status"] for x, y in pairs),
                   reference_pairs=Counter(x["reference"] + "/" + y["reference"] for x, y in pairs))
    if grades is not None:
        outcome["typed_pairs"] = Counter(grades)
    return outcome


def matched(left, right, peer):
    # Counts only. Never add or divide clocks across interfaces or cache strata.
    a = [r for s in left for r in s["samples"]]
    b = [r for s in right for r in s["samples"]]
    grades = [g for s in right for g in s["peer"][peer]]
    per_case = {q: pair_counts(a[i::10], b[i::10], grades[i::10]) for i, q in enumerate(CASES)}
    per_block = [pair_counts(x["samples"], y["samples"], y["peer"][peer])
                 for x, y in zip(left, right, strict=True)]
    result = dict(**pair_counts(a, b, grades), by_case=per_case, by_block=per_block)
    if peer == "cold":
        result["repeat_before_minus_cold_after_pages"] = [
            sum(y["before"]) - sum(x["after"]) for x, y in zip(left, right, strict=True)]
    return result


def comparison_stats(values):
    if None in values or any(v <= 0 for v in values):
        return None
    result = dict(geometric_mean=rounded(geom(values)), median=rounded(median(values)))
    for k, fn in (("geometric_mean", geom), ("median", median)):
        omitted = [fn(values[:i] + values[i + 1:]) for i in BLOCKS]
        result["leave_one_block_out_" + k] = dict(
            values=[rounded(v) for v in omitted], low=rounded(min(omitted)), high=rounded(max(omitted)))
    return result


def tail(a, b):
    if 2 * b > 3 * a:
        return "slower"
    if 2 * a > 3 * b:
        return "faster"
    return None


def paired(left, right, common):
    blocks, ratios, tails = [], [], []
    tallies = Counter()
    rows = {q: [] for q in CASES}
    for b, (x, y) in enumerate(zip(left, right, strict=True)):
        a, z = x["samples"], y["samples"]
        counts = pair_counts(a, z)
        for r, s in zip(a, z, strict=True):
            case = r["case"]
            if verified(r) and verified(s):
                t, u = primary(r), primary(s)
                rows[case].append((t, u))
                if label := tail(t, u):
                    tails.append(dict(block=b, case=case, common=case in common,
                                      candidate=label, control_ns=t, candidate_ns=u))
        first = sum(primary(r) for r in a if r["case"] in common)
        second = sum(primary(r) for r in z if r["case"] in common)
        v = Fraction(first, second) if second else None
        ratios.append(v)
        if common:
            tallies["wins" if second < first else "losses" if second > first else "ties"] += 1
        blocks.append(dict(block=b, **counts, control_ns=first, candidate_ns=second,
                           speedup=rounded(v)))
    per_case = {}
    for q, values in rows.items():
        a, z = sum(t for t, _ in values), sum(u for _, u in values)
        per_case[q] = dict(common=q in common, both_verified=len(values), control_ns=a,
                           candidate_ns=z, candidate_gt_1_5x=tail(a, z))
    return dict(n_common_per_block=len(common), by_block=blocks,
                wins=tallies["wins"], losses=tallies["losses"], ties=tallies["ties"],
                seven_block_speedups=comparison_stats(ratios), both_verified_by_case=per_case,
                individual_gt_1_5x=tails)


def stratum(arms):
    excluded = {q: [] for q in CASES}
    for p, sessions in arms.items():
        for s in sessions:
            for r in s["samples"]:
                if not verified(r):
                    excluded[r["case"]].append(dict(block=s["block"], policy=p,
                                                     status=r["status"], reference=r["reference"]))
    common = [q for q in CASES if not excluded[q]]
    return dict(common_cases=common, excluded={q: v for q, v in excluded.items() if v},
                arms={p: arm(group, common) for p, group in arms.items()},
                paired={z + "_vs_" + a: paired(arms[a], arms[z], common) for a, z in PAIRS})


def summarize(panel):
    check_panel(panel)
    lookup = {(s["mode"], s["cache"], s["policy"]): [] for s in panel}
    for s in panel:
        lookup[s["mode"], s["cache"], s["policy"]].append(s)
    scores = {m + "." + c: stratum({p: lookup[m, c, p] for p in POLICIES})
              for m in MODES for c in CACHES}
    caches = {m: {p: matched(lookup[m, "cold", p], lookup[m, "repeat", p], "cold")
                  for p in POLICIES} for m in MODES}
    modes = {c: {p: matched(lookup["ids", c, p], lookup["http", c, p], "ids")
                 for p in POLICIES} for c in CACHES}
    rows = [r for s in panel for r in s["samples"]]
    return dict(format="wdbench-crj-rotations-v1", sessions=len(panel), **coverage(rows),
                strata=scores, cold_vs_repeat=caches, ids_vs_http=modes)
