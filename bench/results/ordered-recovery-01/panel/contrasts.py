"""Reproduce the registered paired summaries, retaining all losses before rounding."""
from fractions import Fraction
from itertools import product
from math import exp, log, prod

from evidence import APIS, ARMS, BLOCKS, SECTIONS
from oracle import BASES

PAIRS = ("CR", "CA", "RA", "SR", "SA", "SC")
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
    assert {len(b) for b in block} in ({1}, {2}, {12}, {22})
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
                             candidate_route=a["predicted_action"], control_route=z["predicted_action"],
                             hidden_sensitive=a["hidden_sensitive"],
                             candidate_ns=a["ns"], control_ns=z["ns"], ratio=gm([ratio]), loss=ratio > 1))
        dx, dy = (distribution(v["ns"] for v in arm) for arm in (x, y))
        metrics = {k[:-3]: Fraction(dx[k], dy[k]) for k in ("total_ns", *LEVELS)}
        block_metrics.append(metrics)
        tables["blocks"].append(dict(**descriptor, n=len(keys), gm=gm(ratios), loss=prod(ratios) > 1,
                                    call_losses=sum(v > 1 for v in ratios), candidate_ns=dx["total_ns"],
                                    control_ns=dy["total_ns"],
                                    **{k + "_ratio": gm([v]) for k, v in metrics.items()}))
    tables["actions"].extend(rows)
    table = dict(**schema, **summarize(rows))
    for k in block_metrics[0]:
        table["block_" + k] = gm(m[k] for m in block_metrics)
    for k in ("total_ns", *LEVELS):
        table["pooled_" + k[:-3]] = gm([Fraction(population[candidate][k], population[control][k])])
    tables["ratios"].append(table)
    for key in keys:
        first = cell[0, key, candidate]
        attrs = dict(key=key, candidate_route=first["predicted_action"],
                     control_route=cell[0, key, control]["predicted_action"],
                     **{k: first[k] for k in ("inner", "start", "rows", "hidden_sensitive", "histograms", "interior")})
        tables["keys"].append(dict(**schema, **attrs, **summarize([r for r in rows if r["key"] == key])))


def compare(checked):
    tables = {k: [] for k in ("latency", "actions", "blocks", "ratios", "keys", "worker_ratios", "prior", "matched")}
    for api, sweep, section in product(APIS, (0, 1), SECTIONS):
        group = dict(api=api, sweep=sweep, section=section)
        cell = {(r["block"], r["key"], r["arm"]): r for r in checked["timed"]
                if (r["api"], r["sweep"], r["section"]) == (api, sweep, section)}
        assert len(cell) == 576
        keys = [f"{section}-{name}" for name in BASES]
        population = {}
        for arm in ARMS:
            population[arm] = distribution(cell[b, k, arm]["ns"] for b, k in product(BLOCKS, keys))
            tables["latency"].append(dict(**group, arm=arm, **population[arm]))
        for pair in PAIRS:
            score_pair(tables, cell, population, group, keys, pair)
    procs = {(r["api"], r["block"], r["arm"]): r for r in checked["workers"]}
    assert len(procs) == 96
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
    old_panels(tables, checked["timed"])
    return tables


def old_panels(tables, timed):
    # Regroup the registered contrasts by prior route. Cross/stress matches
    # also require equal answer hashes, independently verified in oracle.py.
    for api, sweep in product(APIS, (0, 1)):
        same = [r for r in tables["actions"] if (r["api"], r["sweep"]) == (api, sweep)
                and r["section"] in {"random", "stress"}]
        clocks = {(r["block"], r["key"], r["arm"]): r["ns"] for r in timed
                  if (r["api"], r["sweep"]) == (api, sweep)}
        for scope, bases in (("narrow", [k for k in BASES if k != "tightwide"]), ("prior_decline", ["tightwide"])):
            spec = dict(api=api, sweep=sweep, scope=scope)
            for pair in PAIRS:
                group = [r for r in same if r["pair"] == pair and r["key"].split("-")[1] in bases]
                a, b = (distribution(r[k] for r in group) for k in ("candidate_ns", "control_ns"))
                stats = {k[:-3] + "_ratio": gm([Fraction(a[k], b[k])]) for k in ("total_ns", *LEVELS)}
                tables["prior"].append(dict(**spec, pair=pair, **summarize(group),
                                            candidate_ns=a["total_ns"], control_ns=b["total_ns"], **stats))
            ratios = {arm: [Fraction(clocks[b, "cross-" + k, arm], clocks[b, "stress-" + k, arm])
                            for b, k in product(BLOCKS, bases)] for arm in ARMS}
            result = dict(**spec, n=len(bases) * len(BLOCKS))
            for arm, data in ratios.items():
                result["cross_over_stress_" + arm] = gm(data)
            for pair in PAIRS:
                u, v = pair
                result["relative_" + pair] = gm(x / y for x, y in zip(ratios[u], ratios[v], strict=True))
            tables["matched"].append(result)


def decision(tables):
    primary = [r for r in tables["ratios"] if (r["section"], r["pair"]) == ("fresh", "CR")]
    repeat = [r for r in tables["ratios"] if (r["section"], r["pair"]) == ("fresh", "SR")]
    assert len(primary) == len(repeat) == 4
    checks = ("earlier", "later", "forward", "reverse", "omit_mirror_max")
    fits = all(r["gm"] < 0.90 and all(r[k] < 1 for k in checks) for r in primary)
    changed = [[r["api"], r["sweep"], r["pair"], r["gm"]] for r in tables["prior"]
               if r["scope"] == "narrow" and r["pair"] in ("CR", "SC") and not 0.95 <= r["gm"] <= 1.05]
    sham = [[r["api"], r["sweep"], r["section"], r["gm"]] for r in tables["ratios"]
            if r["pair"] == "SC" and not 0.95 <= r["gm"] <= 1.05]
    tails = [[r["api"], r["sweep"], r["section"], r["pair"], r["pooled_p99"]] for r in tables["ratios"]
             if r["pooled_p99"] > 1.10]
    return dict(primary=primary, meets_directional_target=fits and all(r["gm"] < 1 for r in repeat),
                unchanged_flags=changed, sham_flags=sham, pooled_p99_flags=tails)
