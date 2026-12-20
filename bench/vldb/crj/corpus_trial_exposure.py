"""Account for every assigned slot, including failures, changed process generations and setup."""
from collections import Counter, defaultdict

from corpus_pack import require


def histories(rows):
    """Follow process-local slots before any query-specific filtering."""
    start = None
    slot = 0
    for row in rows:
        current = row["worker"], row["start"]
        slot = slot+1 if current == start else 1
        start = current
        yield row, slot


def partition(left, right, keys):
    """Separate request wall differences by outcome and generation, even for censored stages."""
    strata = defaultdict(Counter)
    by_query = defaultdict(Counter)
    changed_history = defaultdict(list)
    for (a, i), (b, j) in zip(histories(left), histories(right), strict=True):
        require(all(a[k] == b[k] for k in ("block", "id", "repeat")), "wrong paired history")
        if a["id"] not in keys:
            continue
        key = a["id"]
        name = a["status"]+"->"+b["status"]
        cost = b["wall_ns"] - a["wall_ns"]
        strata[name].update(n=1, control_ns=a["wall_ns"], treatment_ns=b["wall_ns"], delta_ns=cost)
        by_query[key].update(n=1, delta_ns=cost, wins=int(cost < 0), ties=int(cost == 0), losses=int(cost > 0))
        if (a["start"], i) != (b["start"], j):
            changed_history[key].append(dict(block=a["block"], transition=name,
                                             control=[a["worker"], a["start"], i],
                                             treatment=[b["worker"], b["start"], j], delta_ns=cost))
    require(set(by_query) == set(keys), "unpaired history")
    delta = sum(v["delta_ns"] for v in strata.values())
    require(delta == sum(v["delta_ns"] for v in by_query.values()), "transition accounting")
    return dict(delta_ns=delta, by_status=strata, by_query=by_query, changed_history=changed_history)


def total(rows, field):
    values = [r["cgroup"][field+"_delta"] for r in rows]
    return sum(values) if None not in values else None


def job(run, validated):
    meta, arms, segments = validated
    planned = Counter(arm for _, arm in meta["schedule"])
    totals = {}
    attempts = starts = wall = 0
    for arm, rows in arms.items():
        by_status = Counter()
        for row in rows:
            by_status[row["status"]] += row["wall_ns"]
        ns = sum(by_status.values())
        n = len(segments[arm])
        require(n >= planned[arm], "missing initial launch")
        totals[arm] = dict(launches=planned[arm], restarts=n-planned[arm], statuses_ns=by_status, wall_ns=ns,
                           read_bytes=total(rows, "read_bytes"), major_faults=total(rows, "pgmajfault"),
                           missing_read_samples=sum(r["cgroup"]["read_bytes_delta"] is None for r in rows))
        wall += ns
        starts += n
        attempts += len(rows)
    time = run["utc_seconds"]
    duration = (time["complete"]-time["started"])*10**9
    residual = duration - wall
    require(residual > -10**9, "concurrent wall times or inconsistent job markers")
    return dict(arms=totals, attempts=attempts, scheduled=len(meta["schedule"]), starts=starts,
                wall_ns=wall, job_ns=duration, outside_attempts_ns=residual,
                outside_attempts_interval_ns=[max(0, residual-10**9), residual+10**9])
