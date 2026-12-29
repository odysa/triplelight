"""Descriptive matched summaries for a fresh, verified campaign only."""

import csv
from collections import defaultdict
from itertools import product
from statistics import geometric_mean as gm

from design import APIS, MODES
from pages import require

PAIRS = ("WC", "DW", "DC", "SC", "WS", "DS", "CA", "SA", "WA", "DA")


def percentile(values, p):
    return sorted(values)[(len(values) * p - 1) // 100]


def by_action(series, skip=0):
    totals = defaultdict(int)
    for i, (ordinal, ns) in enumerate(series.items()):
        if i >= skip:
            totals[ordinal % 160 // 4] += ns
    return totals


def block(x, y, skip=0):
    require(list(x) == list(y), "query order differs")
    a, b = by_action(x, skip), by_action(y, skip)
    require(len(a) == 40 - int(len(x) == 160 and skip == 4), "action coverage")
    return gm(a[k] / b[k] for k in a)


def compare(base, pair, records, positions, rss, actions, losses):
    x, y = pair
    scope = dict(**base, pair=pair)
    rows = records[x]
    controls = records[y]
    values = [block(a, b) for a, b in zip(rows, controls, strict=True)]
    order = [positions[x][i] < positions[y][i] for i in range(10)]
    earlier = [v for v, test in zip(values, order, strict=True) if test]
    later = [v for v, test in zip(values, order, strict=True) if not test]
    require(len(earlier) == len(later) == 5, "order balance")
    action_costs = defaultdict(list)
    differences = []
    for i, (a, b) in enumerate(zip(rows, controls, strict=True)):
        left, right = by_action(a), by_action(b)
        for k in left:
            action_costs[k].append(left[k] / right[k])
        for k in a:
            differences.append(a[k] - b[k])
            if a[k] > b[k]:
                losses.append(
                    dict(
                        **scope,
                        block=i,
                        ordinal=k,
                        numerator_ns=a[k],
                        denominator_ns=b[k],
                    )
                )
    for k, ratios in sorted(action_costs.items()):
        actions.append(
            dict(**scope, action=k, gm=gm(ratios), slower=sum(v > 1 for v in ratios))
        )
    pairs = [gm(values[i : i + 2]) for i in range(0, 10, 2)]
    omit = [gm(pairs[:i] + pairs[i + 1 :]) for i in range(5)]
    point = dict(
        **scope,
        equal_action_gm=gm(values),
        drop_first=gm(block(a, b, 1) for a, b in zip(rows, controls, strict=True)),
        drop_quartet=gm(block(a, b, 4) for a, b in zip(rows, controls, strict=True)),
        total_gm=gm(
            sum(a.values()) / sum(b.values())
            for a, b in zip(rows, controls, strict=True)
        ),
        rss_gm=gm(rss[x][b] / rss[y][b] for b in range(10)),
        first_half=gm(values[:5]),
        second_half=gm(values[5:]),
        earlier=gm(earlier),
        later=gm(later),
        omit_pair_low=min(omit),
        omit_pair_high=max(omit),
        faster=sum(d < 0 for d in differences),
        tied=differences.count(0),
        slower=sum(d > 0 for d in differences),
        **{f"block{i}": v for i, v in enumerate(values)},
        **{f"pair{i}": v for i, v in enumerate(pairs)},
    )
    # All factors are positive. Blockwise extrema attain the full envelope.
    for label, f in (("low", min), ("high", max)):
        point["control_" + label] = (
            gm(f(block(rows[i], records[c][i]) for c in "CS") for i in range(10))
            if x in "WD" and y in "CS"
            else ""
        )
    return point


def reduce(calls, workers):
    require(len(workers) == 100 and len(calls) in (32000, 64000), "campaign dimensions")
    assignments = {(r["api"], r["mode"], r["block"]): r for r in workers}
    elapsed = defaultdict(dict)
    drops = defaultdict(int)
    for r in calls:
        key = r["api"], r["sweep"], r["mode"], r["block"]
        require(r["ordinal"] not in elapsed[key], "duplicate timing")
        elapsed[key][r["ordinal"]] = r["ns"]
        drops[key] += r["drop_ns"]
    comparisons, latency, actions, losses = [], [], [], []
    for api, sweep in product(APIS, range(2)):
        scope = dict(api=api, sweep=sweep)
        groups = {a: [elapsed[api, sweep, a, b] for b in range(10)] for a in MODES}
        positions = {
            a: [assignments[api, a, b]["position"] for b in range(10)] for a in MODES
        }
        rss = {
            a: [assignments[api, a, b]["peak_bytes"] for b in range(10)] for a in MODES
        }
        for arm, blocks in groups.items():
            values = [v for data in blocks for v in data.values()]
            total = sum(values)
            drop = sum(drops[api, sweep, arm, b] for b in range(10))
            latency.append(
                dict(
                    **scope,
                    mode=arm,
                    requests=len(values),
                    ns=total,
                    query_plus_drop_ns=total + drop,
                    p50_ns=percentile(values, 50),
                    p95_ns=percentile(values, 95),
                    p99_ns=percentile(values, 99),
                    serial_qps=len(values) * 1e9 / total,
                    worker_peak_bytes=max(rss[arm]),
                )
            )
        for pair in PAIRS:
            comparisons.append(
                compare(scope, pair, groups, positions, rss, actions, losses)
            )
    return dict(
        latency=latency, comparisons=comparisons, actions=actions, losses=losses
    )


def write(destination, calls, workers):
    tables = reduce(calls, workers)
    destination.mkdir()
    for name, data in dict(calls=calls, workers=workers, **tables).items():
        with (destination / (name + ".tsv")).open("x", newline="") as f:
            keys = (
                list(data[0])
                if data
                else [
                    "api",
                    "sweep",
                    "pair",
                    "block",
                    "ordinal",
                    "numerator_ns",
                    "denominator_ns",
                ]
            )
            writer = csv.DictWriter(
                f, fieldnames=keys, delimiter="\t", lineterminator="\n"
            )
            writer.writeheader()
            writer.writerows(data)
