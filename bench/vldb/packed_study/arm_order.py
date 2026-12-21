"""Stability of matched time comparisons when both arm orders are observed.

The caller verifies the complete trial first. Every time comes from one
worker under an identical query, phase, interface, group and turn.
"""
from collections import Counter, defaultdict
from statistics import median


def phase(row):
    if "cycle" in row:
        if row["cycle"] < 0:
            return "prologue"
        return "first_cycle" if not row["cycle"] else "repeat"
    if row["repeat"]:
        return "warm"
    if row["resident_bytes"] is None:
        return "uncontrolled"
    return "first_residual" if row["resident_bytes"] else "cold"


def aggregate(rows):
    by_cell = defaultdict(list)
    for row in rows:
        if row["kind"] != "query":
            continue
        if row.get("status") != "ok" or row["turn"] not in (0, 1):
            raise ValueError("unverified worker")
        group = row.get("panel", row.get("group"))
        key = row["mode"], group, phase(row), row["query"], row["arm"], row["turn"]
        value = row["ids_ns"] if row["mode"] == "ids" else row["wall_ns"]
        if not 0 < value <= row["wall_ns"]:
            raise ValueError("invalid query clock")
        by_cell[key].append((row["ordinal"], value))
    cells = {}
    for key, values in by_cell.items():
        workers, durations = zip(*values)
        if len(set(workers)) != 1:
            raise ValueError("worker changed within cell")
        cells[key] = (workers[0], median(durations))
    return cells


def contrasts(schedule):
    """Use only the arm pairs included in the trial's original replay."""
    if "by_query" in schedule:
        for path, metadata in schedule["by_query"].items():
            mode, group, state, stage, query = path.split("/")
            for control in metadata["paired_time_ratios"]:
                yield (mode, group, stage, control, state), query, metadata["paired_time_ratios"][control]
    else:
        for path, observations in schedule["paired_time_ratios"].items():
            group, mode, stage, control, state = path.split("/")
            for query in observations:
                yield (mode, group, stage, control, state), query, observations[query]


def both_orders(cells, key, query, original, progressive):
    mode, group, stage, control, state = key
    pairs, left, right = {}, [], []
    for turn in (0, 1):
        common = mode, group, stage, query
        base, t0 = cells[(*common, control, turn)]
        candidate, t1 = cells[(*common, state, turn)]
        left.append(t0)
        right.append(t1)
        if base == candidate:
            raise ValueError("comparison used a single worker")
        pairs["earlier" if candidate < base else "later"] = t1 / t0
    if len(pairs) != 2:
        raise ValueError("arm order was not reversed")
    times = tuple(pairs.values())
    pooled = median(right) / median(left)
    paired = median(times)
    if original is not None and (paired if progressive else pooled) != original:
        raise ValueError("inconsistent published time comparison")
    if max(times) < 1:
        label = "both_faster"
    elif min(times) > 1:
        label = "both_slower"
    elif 1 in times:
        label = "includes_tie"
    else:
        label = "reversal"
    return dict(outcome=label, paired=paired, pooled=pooled,
                median_order_reversal=(paired < 1 < pooled or pooled < 1 < paired), **pairs)


def summarize(rows, schedule, adjacent=None):
    cells = aggregate(rows)
    pairs = defaultdict(dict)
    for key, query, original in contrasts(schedule):
        pairs["/".join(key)][query] = both_orders(cells, key, query, original, "by_query" in schedule)
    if adjacent:
        for (mode, group, stage, query, arm, turn) in cells:
            if turn or group not in adjacent:
                continue
            for control, state in adjacent[group]:
                if state == arm and (mode, group, stage, query, control, 0) in cells:
                    key = mode, group, stage, control, state
                    pairs["/".join(key)][query] = both_orders(cells, key, query, None, False)
    output = {}
    for name, comparisons in sorted(pairs.items()):
        outcomes = Counter(x["outcome"] for x in comparisons.values())
        output[name] = dict(
            matched=len(comparisons), counts=outcomes,
            paired_median=median(x["paired"] for x in comparisons.values()),
            pooled_median=median(x["pooled"] for x in comparisons.values()),
            earlier_median=median(x["earlier"] for x in comparisons.values()),
            later_median=median(x["later"] for x in comparisons.values()),
            alternative_reversals=sum(x["median_order_reversal"] for x in comparisons.values()),
            comparisons=comparisons,
        )
    return output


def crossover(ratios):
    """First cycle after which both orders stay faster through the observed end."""
    start = None
    for cycle in reversed(range(len(ratios[0]))):
        if any(values[cycle] >= 1 for values in ratios):
            break
        start = cycle
    return start


def cumulative(rows, cycles, pairs):
    """Per-worker prefix sums include any observed preparation queries.

    Runs do not time startup as a query. Stop at observed cycles, including
    the first, without extrapolating a steady state or attributing prologue
    cost to the first query alone.
    """
    workers = {}
    for r in rows:
        if r["kind"] != "query":
            continue
        if r["status"] != "ok" or not -1 <= r["cycle"] < cycles:
            raise ValueError("missing or invalid clock")
        key = r["mode"], r["group"], r["turn"], r["arm"]
        worker = workers.setdefault(key, dict(ordinal=r["ordinal"], ticks=Counter()))
        if worker["ordinal"] != r["ordinal"]:
            raise ValueError("wrong worker")
        worker["ticks"][r["cycle"]] += r["ids_ns"] if r["mode"] == "ids" else r["wall_ns"]

    def times(worker):
        counters = worker["ticks"]
        data = []
        total = counters[-1]
        for cycle in range(cycles):
            if counters[cycle] <= 0:
                raise ValueError("missing measured cycle")
            total += counters[cycle]
            data.append(total)
        return data

    output = {}
    for mode, group in sorted({k[:2] for k in workers}):
        for control, state in pairs:
            turns = {}
            for turn in (0, 1):
                left, right = (workers[mode, group, turn, arm] for arm in (control, state))
                before = right["ordinal"] < left["ordinal"]
                if right["ordinal"] == left["ordinal"]:
                    raise ValueError("same worker")
                turns["earlier" if before else "later"] = [
                    b/a for a, b in zip(times(left), times(right), strict=True)]
            if len(turns) != 2:
                raise ValueError("order did not reverse")
            output["/".join((mode, group, control, state))] = dict(
                first_stable_lead=crossover(list(turns.values())), **turns)
    return output


def profile(rows):
    """Retain worker identity and separate startup-inclusive physical reads."""
    groups = defaultdict(list)
    workers = {}
    for row in rows:
        if row["kind"] != "query":
            continue
        ordinal = row["ordinal"]
        delta = row["read_bytes"] - workers.get(ordinal, 0)
        workers[ordinal] = row["read_bytes"]
        group = row.get("panel", row.get("group"))
        key = "/".join((row["mode"], group, phase(row), row["query"], row["arm"], str(row["turn"])))
        groups[key].append((row, delta))
    output = {}
    for key, values in groups.items():
        block, reads = zip(*values)
        first = block[0]
        if len({r["ordinal"] for r in block}) != 1 or min(reads) < 0:
            raise ValueError("inconsistent worker statistics")
        field = "ids_ns" if first["mode"] == "ids" else "wall_ns"
        output[key] = dict(worker=first["ordinal"], calls=len(block), startup_ns=first["startup_ns"],
                           median_ns=median(r[field] for r in block),
                           sum_ns=sum(r[field] for r in block),
                           max_hwm_bytes=max(r["hwm_bytes"] for r in block),
                           sum_read_bytes=sum(reads))
    return output
