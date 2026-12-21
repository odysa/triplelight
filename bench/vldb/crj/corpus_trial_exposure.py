"""Account for every assigned slot, including failures, changed process generations and setup."""
from collections import Counter, defaultdict
from fractions import Fraction
from math import prod

import corpus_completion as completion
from corpus_trial_deadlines import strict_intervals
from corpus_mirror_design import Ratio
from corpus_pack import require, same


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


def assigned_waits(left, right, keys, horizon, budget):
    """Charge failures the full horizon. Bound unmeasured startup costs on the true first slots."""
    arms = {}
    by_status = Counter()
    slots = []
    clocks = []
    exposed = dict(restart=[], startup=[])
    for name, rows in (("control", left), ("treatment", right)):
        selected = [(r, i) for r, i in histories(rows) if r["id"] in keys]
        walls = {j: r["wall_ns"] for j, (r, _) in enumerate(selected) if r["status"] == "ok"}
        clocks.append(list(walls.values()))
        first = {j for j, (_, i) in enumerate(selected) if i == 1}
        restarts = {j for j in first if selected[j][0]["start"] > 1}
        charged = [min(horizon, walls.get(j, horizon)) for j in range(len(selected))]
        slots.append([(r["id"], r["status"], t) for (r, _), t in zip(selected, charged)])
        estimates = {}
        for model, recipients in (("restart", restarts), ("startup", first)):
            exposed[model].append([w for j, w in walls.items() if j in recipients])
            bounds = completion.bounds(walls, recipients, budget, horizon)
            area, exact = bounds["integrated_typed_ns"]
            require(exact + sum(charged) == len(selected) * horizon, "restricted wait disagreement")
            estimates[model] = dict(recipients=len(recipients), max_extra_ns=exact-area,
                                    by_horizon=bounds["typed_by_deadline"])
        arms[name] = dict(n=len(selected), wait_ns=sum(charged), **estimates)
    for (x, a, u), (y, b, v) in zip(*slots, strict=True):
        require(x == y, "unpaired wait")
        by_status[a+"->"+b] += v-u
    c, t = arms.values()
    delta = t["wait_ns"]-c["wait_ns"]
    require(delta == sum(by_status.values()), "restricted transition accounting")
    # Both arms draw on the same budget. Each extremum allocates only to
    # the arm that increases the magnitude in the desired direction.
    intervals = {k: [delta-c[k]["max_extra_ns"], delta+t[k]["max_extra_ns"]] for k in ("restart", "startup")}
    ranges = {k: strict_intervals(clocks, v, budget, horizon) for k, v in exposed.items()}
    return dict(horizon_ns=horizon, residual_upper_ns=budget, arms=arms, delta_ns=delta,
                by_status_ns=by_status, interval_ns=intervals, strict_advantage_ns=ranges)


def completion_bounds(summary, meta, groups):
    for pair in summary["pairs"].values():
        if "assigned_wall" in pair:
            pair["restricted_wait"] = assigned_waits(
                groups[pair["control"]], groups[pair["treatment"]], pair["transitions"],
                meta["timeout_s"] * 10**9, summary["exposure"]["outside_attempts_interval_ns"][1])


def sensitivity(left, right, common, mode):
    """Retain one whole launch per arm per block, or omit one common query from the block median ratio."""
    if not common:
        return None
    output = []
    for block in (0, 1):
        pairs = []
        for rows in (left, right):
            slots = defaultdict(dict)
            for row in rows:
                if row["id"] in common and row["block"] == block:
                    require(row["status"] == "ok" and row["id"] not in slots[row["worker"]],
                            "invalid common exposure")
                    slots[row["worker"]][row["id"]] = row[mode + "_ns"]
            require(len(slots) == 2 and all(list(values) == common for values in slots.values()),
                    "incomplete mirror pair")
            pairs.append(slots)
        a, b = pairs
        n = len(common)
        launches = []
        for i, x in a.items():
            for j, y in b.items():
                ratio = Ratio(prod(Fraction(x[k], y[k]) for k in common), n)
                launches.append(dict(control=i, treatment=j, ratio_ppm=ratio.ppm(), sign=ratio.direction()))
        # The median of two measurements is their arithmetic mean, so the common factor 2 cancels.
        ratios = {k: Fraction(sum(x[k] for x in a.values()), sum(y[k] for y in b.values())) for k in common}
        ordinary = prod(ratios.values())
        omitted = {}
        if n > 1:
            for key, value in ratios.items():
                ratio = Ratio(ordinary / value, n-1)
                omitted[key] = dict(ratio_ppm=ratio.ppm(), sign=ratio.direction())
        output.append(dict(block=block, ratio_ppm=Ratio(ordinary, n).ppm(), launches=launches,
                           omit_one_query=omitted))
    return output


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


def matched_interfaces(panels):
    """Pair corresponding attempts across interfaces only for outcomes and answer checks."""
    output = {}
    for phase, jobs in panels.items():
        if len(jobs) == 1:
            continue
        left, right = jobs["ids"], jobs["http"]
        require(list(left) == list(right), "unmatched interface policies")
        comparisons = {}
        for arm in left:
            matched = rows = 0
            transitions = Counter()
            changes = []
            for a, b in zip(left[arm], right[arm], strict=True):
                require(all(a[k] == b[k] for k in ("worker", "block", "arm", "repeat", "id")),
                        "unmatched interface assignments")
                state = a["status"] + "->" + b["status"]
                transitions[state] += 1
                if a["status"] != b["status"]:
                    changes.append(dict(worker=a["worker"], id=a["id"], transition=state))
                elif a["status"] == "ok":
                    require(same(a["typed"], b["typed"]), "cross-interface answer drift")
                    matched += 1
                    rows += a["typed"][0]
            comparisons[arm] = dict(pairs=sum(transitions.values()), same_typed=matched, matched_rows=rows,
                                    ids_to_http=transitions, changes=changes)
        output[phase] = comparisons
    return output
