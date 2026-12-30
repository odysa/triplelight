"""Paired comparisons on common attempts and, separately, common deliveries."""
from collections import defaultdict

from records import CLOCKS, ORDER, PAIRS, require, verified
from tables import histogram, ratio, tsv


def paired(rows):
    return [(l,r) for l,r in rows if verified(l) and verified(r)]


def joint(rows):
    return [(l,r) for l,r in rows if l["issued"] and r["issued"]]


def label(i,j):
    return dict(left=ORDER[i], right=ORDER[j])


def starts(run):
    first = {}
    for r in run:
        if r["issued"]:
            first.setdefault(r["start"], r["position"])
    return first


def exposure(names, pairs, roster):
    attempts = joint(pairs)
    n = len(attempts)
    delivered = paired(attempts)
    both = len(delivered)
    lost = sum(verified(l) and not verified(r) for l,r in attempts)
    gained = sum(verified(r) and not verified(l) for l,r in attempts)
    eligible = sum(row["authority"] in ("v3","hdt") for row in roster[:n])
    left = sum(l["issued"] and not r["issued"] for l,r in pairs)
    right = sum(r["issued"] and not l["issued"] for l,r in pairs)
    yield dict(**names, assigned=len(pairs), joint=n, joint_referenced=eligible, both_verified=both,
               both_v3=sum(l["primary"] == "match" for l,r in delivered),
               both_hdt=sum(l["secondary"] == "match" for l,r in delivered),
               joint_lost=lost, joint_gained=gained, joint_neither=n-both-gained-lost,
               joint_verified_left=both+lost, joint_verified_right=both+gained,
               joint_rate_left=ratio(both+lost,n), joint_rate_right=ratio(both+gained,n),
               left_alone_issued=left, right_alone_issued=right,
               left_alone_verified=sum(verified(l) and not r["issued"] for l,r in pairs),
               right_alone_verified=sum(verified(r) and not l["issued"] for l,r in pairs),
               both_unissued=len(pairs)-n-left-right)


def transitions(names, pairs):
    buckets = defaultdict(list)
    for l,r in pairs:
        buckets[l["status"],r["status"]].append((l,r))
    for (a,b), subset in sorted(buckets.items()):
        fields = {}
        for clock in CLOCKS:
            for side, pos in (("left",0),("right",1)):
                values = [row[pos][clock] for row in subset if row[pos].get(clock) is not None]
                fields[side+"_"+clock+"_n"] = len(values)
                fields[side+"_"+clock+"_sum"] = sum(values) if values else None
        yield dict(**names, left_status=a, right_status=b, n=len(subset), **fields)


def duration(names, group, cases):
    """Each clock gets a paired complete-case denominator, including native failures."""
    for clock in CLOCKS:
        xs = [(l[clock],r[clock]) for l,r in cases if l.get(clock) is not None and r.get(clock) is not None]
        before = [x for x,y in xs]
        after = [y for x,y in xs]
        a,b = histogram(before,"left_"),histogram(after,"right_")
        if not xs:
            a["left_sum"] = b["right_sum"] = None
        yield dict(**names, subset=group, clock=clock, positions=len(cases),
                   missing_either=len(cases)-len(xs), **a, **b,
                   right_faster=sum(y < x for x,y in xs), tied=sum(y == x for x,y in xs),
                   right_slower=sum(y > x for x,y in xs),
                   faster_over_1p5x=sum(2*x > 3*y for x,y in xs),
                   slower_over_1p5x=sum(2*y > 3*x for x,y in xs),
                   sum_right_over_left=ratio(sum(after),sum(before)),
                   median_right_over_left=median_ratio(xs))


def median_ratio(values):
    if not values:
        return None
    ordered = sorted(y/x for x,y in values)
    return f"{ordered[(len(ordered)-1)//2]:.6f}"


def details(names, p, q, reference, first_left, first_right):
    return dict(**names, position=p["position"], case=p["case"], reference=reference,
                left_worker_since=first_left[p["start"]], right_worker_since=first_right[q["start"]],
                left_status=p["status"], right_status=q["status"], left_rows=p["rows"],
                right_rows=q["rows"], left_wall_ns=p["wall_ns"], right_wall_ns=q["wall_ns"],
                left_native_ns=p["native_ns"], right_native_ns=q["native_ns"],
                left_call_ns=p["call_ns"], right_call_ns=q["call_ns"])


def common_window(runs, roster):
    columns = list(zip(*runs,strict=True))
    joint_ids = [i for i,col in enumerate(columns) if all(r["issued"] for r in col)]
    delivered_ids = [i for i,col in enumerate(columns) if all(verified(r) for r in col)]
    require(joint_ids == list(range(len(joint_ids))), "common window")
    for arm,run in zip(ORDER,runs,strict=True):
        positions = [run[k] for k in joint_ids]
        delivered = [run[k] for k in delivered_ids]
        yield dict(arm=arm, joint=len(joint_ids), job_verified=sum(verified(r) for r in positions),
                   all_verified=len(delivered_ids),
                   all_v3=sum(r["primary"] == "match" for r in delivered),
                   all_hdt=sum(r["secondary"] == "match" for r in delivered),
                   any_verified=sum(any(verified(r) for r in columns[k]) for k in joint_ids),
                   joint_workers=len({r["start"] for r in positions}),
                   joint_referenced=sum(roster[k]["authority"] in ("v3","hdt") for k in joint_ids),
                   joint_wall_ns=sum(r["wall_ns"] for r in positions),
                   joint_call_ns=sum(r["call_ns"] for r in positions),
                   common_wall_ns=sum(r["wall_ns"] for r in delivered),
                   common_native_ns=sum(r["native_ns"] for r in delivered),
                   common_call_ns=sum(r["call_ns"] for r in delivered))


def evidence_union(runs, roster):
    for group, authority in (("all",None),("v3","v3"),("hdt","hdt"),
                             ("hdt_refusal","hdt_refusal"),("none","none")):
        cohorts = [col for ref,*col in zip(roster,*runs,strict=True)
                   if authority is None or ref["authority"] == authority]
        yield dict(reference=group, assigned_cases=len(cohorts),
                   any_issued=sum(any(r["issued"] for r in col) for col in cohorts),
                   deliveries=sum(verified(r) for col in cohorts for r in col),
                   distinct_verified=sum(any(verified(r) for r in col) for col in cohorts),
                   all_four_verified=sum(all(verified(r) for r in col) for col in cohorts),
                   none_verified=sum(not any(verified(r) for r in col) for col in cohorts))


def losses(runs):
    for col in zip(*runs, strict=True):
        embedded_a, http_b, embedded_b, http_a = col
        if any(verified(a) and b["issued"] and not verified(b)
               for a,b in ((embedded_a,embedded_b),(http_a,http_b))):
            for name,r in zip(ORDER,col,strict=True):
                yield dict(position=r["position"], case=r["case"], arm=name, status=r["status"],
                           rows=r["rows"], wall_ns=r.get("wall_ns"), native_ns=r["native_ns"],
                           call_ns=r.get("call_ns"), primary=r["primary"], secondary=r["secondary"])


def pairing_tables(runs, roster):
    coverage, changes, clocks, shared, discordant = [], [], [], [], []
    universal = {k for k, col in enumerate(zip(*runs,strict=True),1) if all(map(verified,col))}
    for i,j in PAIRS:
        names = label(i,j)
        rows = list(zip(runs[i],runs[j],strict=True))
        coverage.extend(exposure(names,rows,roster))
        changes.extend(transitions(names,rows))
        left,right = starts(runs[i]),starts(runs[j])
        attempts, matched = joint(rows), paired(rows)
        for subset, cases in {
            "both_issued": attempts,
            "both_verified": matched,
            "both_v3": [(a,b) for a,b in matched if a["primary"] == "match"],
            "both_hdt": [(a,b) for a,b in matched if a["secondary"] == "match"],
            "same_worker_origin": [(a,b) for a,b in matched if left[a["start"]] == right[b["start"]]],
            "all_four_verified": [(a,b) for a,b in matched if a["position"] in universal],
            "neither_verified": [(a,b) for a,b in attempts if not verified(a) and not verified(b)],
            "left_verified_only": [(a,b) for a,b in attempts if verified(a) and not verified(b)],
            "right_verified_only": [(a,b) for a,b in attempts if verified(b) and not verified(a)],
        }.items():
            clocks.extend(duration(names,subset,cases))
        for p,q in attempts:
            if verified(p) or verified(q):
                target = shared if verified(p) and verified(q) else discordant
                target.append(details(names,p,q,roster[p["position"]-1]["authority"],left,right))
    return {"overlap.tsv":tsv(coverage), "transitions.tsv":tsv(changes),
            "paired.tsv":tsv(clocks), "matched.tsv":tsv(shared),
            "discordant.tsv":tsv(discordant), "common.tsv":tsv(common_window(runs,roster)),
            "union.tsv":tsv(evidence_union(runs,roster)), "losses.tsv":tsv(losses(runs))}
