"""Stratified paired clocks for native pricing, keeping all registered assignments."""
from collections import Counter
from fractions import Fraction
from itertools import combinations
from statistics import median

import bid_schema as s
from lx_report import (arm, coverage, distribution, geom, matched, pair_counts,
                       primary, rounded, tail, verified)


PRIMARY = ("calibrated0-meeting", "calibrated-meeting")
FOCAL = "c2rpqs/143"


def window(values):
    values = list(values)
    return dict(low=rounded(min(values)), high=rounded(max(values)), values=list(map(rounded, values)))


def series(blocks):
    counts = Counter()
    ratios = []
    for a, b in blocks:
        counts["wins" if a > b else "ties" if a == b else "losses"] += 1
        ratios.append(Fraction(a,b) if b else None)
    s.require(len(ratios) == len(s.BLOCKS), "block count")
    result = dict(sums_ns=blocks, ratios=[rounded(r) for r in ratios],
                  wins=counts["wins"], ties=counts["ties"], losses=counts["losses"])
    # No smoothing. A zero clock makes a log comparison unavailable.
    if all(r and r > 0 for r in ratios):
        result.update(geometric_mean=rounded(geom(ratios)), median=rounded(median(ratios)),
                      leave_out_geomeans=window(geom(ratios[:i]+ratios[i+1:]) for i in s.BLOCKS),
                      leave_out_medians=window(median(ratios[:i]+ratios[i+1:]) for i in s.BLOCKS))
    return result


def complete(cases, group):
    return [q for i,q in enumerate(cases)
            if all(verified(session["samples"][i]) for arm in group for session in arm)]


def comparison(left, right, common):
    """Describe an ordered pair, including failures and incomplete query blocks."""
    per_pair = complete(s.CASES, (left,right))
    rows = {q: [] for q in s.CASES}
    tails, exchanges = [], []
    for block,(x,y) in enumerate(zip(left,right,strict=True)):
        a,b = x["samples"],y["samples"]
        exchanges.append(pair_counts(a,b))
        for p,q in zip(a,b,strict=True):
            if verified(p) and verified(q):
                t,u = primary(p),primary(q)
                case = p["case"]
                rows[case].append((block,t,u))
                if label := tail(t,u):
                    tails.append(dict(block=block, case=case, candidate=label, left_ns=t, right_ns=u))

    def cohort(cases):
        if not cases:
            return None
        s.require(all(q in per_pair for q in cases), "incomplete member")
        return series([(sum(rows[q][i][1] for q in cases),sum(rows[q][i][2] for q in cases))
                       for i in s.BLOCKS])

    details = {}
    for q, values in rows.items():
        t = sum(a for _,a,_ in values)
        u = sum(b for _,_,b in values)
        individual = Counter(tail(a,b) for _,a,b in values)
        details[q] = dict(n=len(values), left_ns=t, right_ns=u, gt_1_5x_on_sums=tail(t,u),
                          slower=individual["slower"], faster=individual["faster"])
    result = dict(common=cohort(common), pair_specific_cases=per_pair, transitions=exchanges,
                  by_case=details, individual_gt_1_5x=tails,
                  focal=cohort([FOCAL]) if FOCAL in per_pair else None)
    result["pair_specific"] = cohort(per_pair) if common != per_pair else result["common"]
    return result


def describe(group, common):
    summary = arm(group, common)
    stats = summary["by_block"]
    samples = [r for session in group for r in session["samples"]]
    matched = [primary(r) for r in samples if verified(r)]
    summary.update(verified_max_ns=max(matched, default=None),
                   wall_all=distribution(r["wall_ns"] for r in samples),
                   all_wall_max_ns=max(r["wall_ns"] for r in samples),
                   total_bracket_ns=sum(z["bracket_ns"] for z in group),
                   overhead_ns=sum(y["outside_exchange_ns"] for y in stats),
                   pressure=sum(y["pressure_events"] for y in stats),
                   kills=sum(y["oom_kills"] for y in stats))
    return summary

def stratum(groups):
    common = complete(s.CASES, groups.values())
    pairs = {b+"_vs_"+a: comparison(groups[a],groups[b],common)
             for a,b in combinations(s.ARMS,2)}
    omissions = []
    for arm_, sessions in groups.items():
        for session in sessions:
            for r in session["samples"]:
                if not verified(r):
                    omissions.append(dict(arm=arm_, block=session["block"], case=r["case"],
                                          status=r["status"], reference=r["reference"]))
    return dict(common_cases=common, excluded=omissions, contrasts=pairs,
                arms={k: describe(g,common) for k,g in groups.items()})


def summarize(panel):
    s.check_panel(panel)
    lookup = {(sess["mode"], sess["cache"], sess["policy"]): [] for sess in panel}
    for sess in panel:
        lookup[sess["mode"], sess["cache"], sess["policy"]].append(sess)
    scores = {m + "." + c: stratum({p: lookup[m, c, p] for p in s.ARMS})
              for m in s.MODES for c in s.CACHES}
    caches = {m: {p: matched(lookup[m, "cold", p], lookup[m, "repeat", p], "cold")
                  for p in s.ARMS} for m in s.MODES}
    modes = {c: {p: matched(lookup["ids", c, p], lookup["http", c, p], "ids")
                 for p in s.ARMS} for c in s.CACHES}
    rows = [r for sess in panel for r in sess["samples"]]
    return dict(format="wdbench-crj-prices-v1", sessions=len(panel), primary=PRIMARY[1]+"_vs_"+PRIMARY[0], **coverage(rows),
                strata=scores, cold_vs_repeat=caches, ids_vs_http=modes)
