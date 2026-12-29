"""Reproduce the registered paired summaries, retaining all losses before rounding."""
from fractions import Fraction
from itertools import product
from math import exp, log, prod

from evidence import APIS, ARMS, BLOCKS, SECTIONS
from oracle import BASES

PAIRS = ("RA", "SA", "SR")
LEVELS = ("p50_ns", "p95_ns", "p99_ns")


def gm(values):
    """Use a log estimate, then prove the six-place result by exact midpoint comparisons."""
    weights = list(values)
    assert weights and min(weights) > 0
    ratio = prod(weights)
    a, b, n = ratio.numerator, ratio.denominator, len(weights)
    scale = 10**6
    k = round(scale * exp((log(a) - log(b)) / n))
    center = a * (2 * scale)**n
    while True:
        lo = b * (2*k - 1)**n if k else -1
        hi = b * (2*k + 1)**n
        if center < lo or (center == lo and k % 2):
            k -= 1
        elif center > hi or (center == hi and k % 2):
            k += 1
        else:
            return k / scale


def distribution(clocks):
    values = sorted(clocks)
    n, total = len(values), sum(values)
    cuts = {f"p{p}_ns": values[(n * p + 99) // 100 - 1] for p in (50, 95, 99)}
    return dict(n=n, total_ns=total, **cuts, max_ns=values[-1], serial_qps=round(n * 1e9 / total, 3))


def summarize(rows):
    block = [[] for _ in BLOCKS]
    for row in rows:
        block[row["block"]].append(Fraction(row["candidate_ns"], row["control_ns"]))
    assert {len(b) for b in block} in ({1}, {12})
    paired = [block[k] + block[k+1] for k in range(0, 12, 2)]
    omitted = [gm(x for j, pair in enumerate(paired) if i != j for x in pair) for i in range(6)]
    values = [v for b in block for v in b]

    def subset(predicate):
        take = {r["block"] for r in rows if predicate(r)}
        assert len(take) == 6
        return gm(v for i in take for v in block[i])

    return dict(n=len(values), gm=gm(values), call_losses=sum(v > 1 for v in values),
                ties=values.count(1), block_losses=sum(prod(b) > 1 for b in block),
                mirror_losses=sum(prod(p) > 1 for p in paired),
                earlier=subset(lambda r: r["earlier"]), later=subset(lambda r: not r["earlier"]),
                ids_first=subset(lambda r: r["lead"] == "ids"), http_first=subset(lambda r: r["lead"] == "http"),
                forward=subset(lambda r: r["block"] % 2 == 0), reverse=subset(lambda r: r["block"] % 2 == 1),
                omit_mirror_min=min(omitted), omit_mirror_max=max(omitted),
                **{f"mirror_{i}": gm(v) for i, v in enumerate(paired)})


def sensitivity(group, rows):
    """Additional descriptive strata. These have no effect on registered estimates."""
    splits = {
        "all": rows,
        "rank": [r for r in rows if r["route"] == "rank"],
        "fallback": [r for r in rows if r["route"] == "fallback"],
        "hidden_sensitive": [r for r in rows if r["hidden_sensitive"]],
    }
    assert [len(v) for v in splits.values()] == [144, 132, 12, 60 if group["section"] == "stress" else 0]
    for stratum, members in splits.items():
        if not members:
            continue
        ratios = [Fraction(r["candidate_ns"], r["control_ns"]) for r in members]
        counts = dict(n=len(members), gm=gm(ratios), losses=sum(v > 1 for v in ratios),
                      max_ratio=gm([max(ratios)]))
        sums = {}
        times = []
        for arm in ("candidate", "control"):
            values = [r[arm + "_ns"] for r in members]
            all_values = [r[arm + "_ns"] for r in rows]
            times.append(sum(values))
            sums[arm + "_ns"] = sum(values)
            sums[arm + "_share"] = gm([Fraction(sum(values), sum(all_values))])
            sums[arm + "_p99_ns"] = distribution(values)["p99_ns"]
        yield dict(**group, stratum=stratum, **counts, **sums, total_ratio=gm([Fraction(*times)]))


def score_pair(tables, cell, population, group, keys, pair):
    candidate, control = pair
    schema = dict(**group, pair=pair)
    rows, block_metrics = [], []
    for b in BLOCKS:
        x = [cell[b, key, candidate] for key in keys]
        y = [cell[b, key, control] for key in keys]
        earlier = x[0]["position"] < y[0]["position"]
        descriptor = dict(**schema, block=b, lead=x[0]["lead"], earlier=earlier)
        ratios = []
        for a, z in zip(x, y, strict=True):
            assert all(a[k] == z[k] for k in ("lead", "ordinal", "key", "case_position", "route"))
            assert earlier == (a["position"] < z["position"])
            ratio = Fraction(a["ns"], z["ns"])
            ratios.append(ratio)
            rows.append(dict(**descriptor, key=a["key"], position=a["case_position"], start=a["start"],
                             route=a["route"], hidden_sensitive=a["hidden_sensitive"],
                             candidate_ns=a["ns"], control_ns=z["ns"], ratio=gm([ratio]), loss=ratio > 1))
        dx, dy = (distribution(v["ns"] for v in arm) for arm in (x, y))
        metrics = {k[:-3]: Fraction(dx[k], dy[k]) for k in ("total_ns", *LEVELS)}
        block_metrics.append(metrics)
        tables["blocks"].append(dict(**descriptor, n=len(keys), gm=gm(ratios), loss=prod(ratios) > 1,
                                    call_losses=sum(v > 1 for v in ratios), candidate_ns=dx["total_ns"],
                                    control_ns=dy["total_ns"],
                                    **{k + "_ratio": gm([v]) for k, v in metrics.items()}))
    tables["actions"].extend(rows)
    tables["strata"].extend(sensitivity(schema, rows))
    table = dict(**schema, **summarize(rows))
    for k in block_metrics[0]:
        table["block_" + k] = gm(m[k] for m in block_metrics)
    for k in LEVELS:
        table["pooled_" + k[:-3]] = gm([Fraction(population[candidate][k], population[control][k])])
    tables["ratios"].append(table)
    for key in keys:
        first = cell[0, key, candidate]
        attrs = {k: first[k] for k in ("key", "route", "start", "rows", "hidden_sensitive", "histograms", "interior")}
        tables["keys"].append(dict(**schema, **attrs, **summarize([r for r in rows if r["key"] == key])))


def compare(checked):
    tables = {k: [] for k in ("latency", "actions", "blocks", "ratios", "keys", "worker_ratios", "strata")}
    for api, sweep, section in product(APIS, (0, 1), SECTIONS):
        group = dict(api=api, sweep=sweep, section=section)
        cell = {(r["block"], r["key"], r["arm"]): r for r in checked["timed"]
                if (r["api"], r["sweep"], r["section"]) == (api, sweep, section)}
        assert len(cell) == 432
        keys = [f"{section}-{name}" for name in BASES]
        population = {}
        for arm in ARMS:
            population[arm] = distribution(cell[b, k, arm]["ns"] for b, k in product(BLOCKS, keys))
            tables["latency"].append(dict(**group, arm=arm, **population[arm]))
        for pair in PAIRS:
            score_pair(tables, cell, population, group, keys, pair)
    procs = {(r["api"], r["block"], r["arm"]): r for r in checked["workers"]}
    assert len(procs) == 72
    for api, b, pair in product(APIS, BLOCKS, PAIRS):
        row = dict(api=api, block=b, pair=pair)
        for k in ("peak_bytes", "wall_ns", "query_ns"):
            x, y = [procs[api, b, arm][k] for arm in pair]
            row["candidate_" + k] = x
            row["control_" + k] = y
            row[k + "_ratio"] = gm([Fraction(x, y)])
        tables["worker_ratios"].append(row)
    for name, which in (("losses", "actions"), ("block_losses", "blocks")):
        tables[name] = [r for r in tables[which] if r["loss"]]
    return tables
