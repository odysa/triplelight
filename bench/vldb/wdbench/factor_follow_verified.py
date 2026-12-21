"""Measure direct, ordered and point reads over the same independent reference groups."""

from collections import Counter

from factor_follow_panel import coupled
from factor_race_report import probes
from factor_scope import require
from factor_verified import arm_totals, compare, main

MODES = ("direct", "joined", "follow")
REVISION = "b5abbe41f6eb871dcf5391640e591e7d81d79e49"


def verify(job, plans):
    direct, ordered, active = (probes(plans[m]) for m in MODES)
    p = plans["follow"]
    hits, misses = coupled(plans["joined"], p)
    if not p["intersections"]:
        require(hits == misses == p["credits"] == 0)
        return "no_intersection"
    require(p["intersections"] == 1 and p["races"] == p["abandoned"] == 0)
    n = job.mandatory
    if p["unions"]:
        q = p["sources"]
        m = q + p["aliases"]
        require(m >= q >= 1)
    else:
        m = q = 1
    require((n + m) * max(ordered, active) <= max(n + m, n + 2*q) * direct)
    if p["joined"]:
        require(p["joined"] == p["unions"] == 1 and n >= 2 and job.shape == "joined")
        require(p["credits"] == 0 and p["base_probes"] >= n * p["live"])
        # Each point needs an earlier alignment and each miss a gap.
        require(p["point_reads"] + misses <= q * p["live"])
        require(2 * max(p["point_reads"], p["meetings"]) + p["base_probes"] <= ordered)
        require((2*n + 2*q) * active <= (2*n + 3*q) * ordered)
        return "joined"
    require(n == 1 and misses <= hits + p["credits"])
    if p["unions"]:
        require(p["unions"] == 1 and m >= 2 and job.shape == "multiple")
        return "multiple"
    return "single"


def versus(a, b):
    return "fewer" if a < b else "more" if a > b else "equal"


def summarize(jobs, rows):
    result = arm_totals(jobs, rows, MODES)
    complete, switches, totals = Counter(), Counter(), Counter()
    for job in jobs:
        data = {m: rows[job, m] for m in MODES}
        if any(r["status"] != "ok" or not r.get("plan") for r in data.values()):
            complete["incomplete"] += 1
            continue
        plans = {m: r["plan"] for m, r in data.items()}
        complete[verify(job, plans)] += 1
        d, w, a = (probes(plans[m]) for m in MODES)
        switches[f"{versus(w, d)}_to_{versus(a, d)}"] += 1
        totals.update(direct=d, joined=w, follow=a, with_attempts=int(plans["follow"]["point_reads"] > 0))
    result.update(checked=complete, versus_direct=switches, complete_work=totals, pairwise={
        "joined_vs_direct": compare(jobs, rows, "direct"),
        "follow_vs_joined": compare(jobs, rows, "joined", "follow"),
        "follow_vs_direct": compare(jobs, rows, "direct", "follow")})
    return result


if __name__ == "__main__":
    main(MODES, REVISION, summarize, __doc__)
