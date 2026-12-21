#!/usr/bin/env python3
"""Fit price-independent choices on observed posting traces and replay each held-out query."""
import argparse
from fractions import Fraction
from itertools import combinations
from pathlib import Path
import sys

from corpus_pack import encoded, require, uint
import corpus_price_game as game
import corpus_v3 as review
from corpus_v3_costs import PRICES, SHARED


def exact(value):
    if isinstance(value, Fraction):
        return value.as_integer_ratio()
    if isinstance(value, dict):
        return {k: exact(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [exact(v) for v in value]
    return value


def counts(queries):
    require(queries, "missing queries")
    names = list(next(iter(queries.values())))
    require(names and all(list(row) == names for row in queries.values()), "incomplete panel")
    require(all(len(pair) == 2 and all(uint(v) for v in pair) for row in queries.values() for pair in row.values()),
            "invalid work count")
    minima = [sum(min(row[a][i] for a in names) for row in queries.values()) for i in (0, 1)]
    totals = {a: [sum(row[a][i] for row in queries.values()) for i in (0, 1)] for a in names}
    return minima, totals


def interpolate(points, masses):
    return [sum(w * points[a][i] for a, w in masses.items()) for i in (0, 1)]


def lower_bound(points, value):
    """Find a supporting line lambda*x + (1-lambda)*y >= value for every recorded arm."""
    low, high = Fraction(0), Fraction(1)
    for x, y in points.values():
        if x > y:
            low = max(low, (value-y)/(x-y))
        elif x < y:
            high = min(high, (value-y)/(x-y))
        else:
            require(y >= value, "dual violation")
    require(low <= high, "no supporting mixture certificate")
    return [low, high]


def pooled(points):
    """Ties favor a pure arm, then the earliest support in registered order."""
    choices = [{a: Fraction(1)} for a in points]
    for a, b in combinations(points, 2):
        u = points[a][0] - points[a][1]
        v = points[b][0] - points[b][1]
        if u*v < 0:
            weight = v/(v-u)
            choices.append({a: weight, b: 1-weight})
    mixtures = [(max(interpolate(points, m)), m) for m in choices]
    optimum, choice = min(mixtures, key=lambda p: p[0])
    return dict(weights=choice, ratio=optimum, certificate=lower_bound(points, optimum))


def endpoints(queries):
    minima, totals = counts(queries)
    if not all(minima):
        return None
    pooled_costs = {a: [Fraction(n, m) for n, m in zip(p, minima)] for a, p in totals.items()}
    local = {}
    for k, row in queries.items():
        for i, endpoint in enumerate(("events", "items")):
            low = min(cost[i] for cost in row.values())
            if low == 0:
                return pooled_costs, {}
            local[k + "/" + endpoint] = {a: Fraction(cost[i], low) for a, cost in row.items()}
    return pooled_costs, local


def fit(queries, any_mix=False):
    data = endpoints(queries)
    if not data or (any_mix and not data[1]):
        return None
    points, local = data
    if any_mix:
        points = {a: [row[a] for row in local.values()] for a in points}
        mixed = game.solve(list(local), points)
    else:
        mixed = pooled(points)
        require(mixed["ratio"] == game.solve(["events", "items"], points)["ratio"], "pooled cross-check")
    scores = {a: max(p) for a, p in points.items()}
    best = min(scores.values())
    winners = [a for a in points if scores[a] == best]
    return dict(scores=scores, pure_ties=winners, pure=dict(weights={winners[0]: Fraction(1)}, ratio=best),
                mixed=mixed)


def assess(queries, costs):
    """Score already locked choices. The per-query comparison can select a different arm at each price."""
    minima, _ = counts(queries)
    require(list(costs) == list(queries), "unscored slot")
    totals = [sum(pair[i] for pair in costs.values()) for i in (0, 1)]
    ratio = max(Fraction(n, m) for n, m in zip(totals, minima)) if all(minima) else None
    individual = {}
    for k, row in queries.items():
        low = [min(v[i] for v in row.values()) for i in (0, 1)]
        individual[k] = max(Fraction(n, m) for n, m in zip(costs[k], low)) if all(low) else None
    any_mix = max(individual.values()) if None not in individual.values() else None
    prices = {}
    for p in PRICES:
        best = {k: min(e+p*u for e, u in row.values()) for k, row in queries.items()}
        loss = {k: e+p*u-best[k] for k, (e, u) in costs.items()}
        require(min(loss.values()) >= 0, "negative observed loss")
        prices[str(p)] = dict(chooser=sum(best.values()), excess=sum(loss.values()), by_id=loss)
    return dict(expected=totals, pooled_ratio=ratio, any_mix_ratio=any_mix, by_query=individual, at_price=prices)


def study(queries, any_mix=False):
    if not queries:
        return dict(unavailable="no common queries")
    selected = fit(queries, any_mix)
    if selected is None:
        return dict(unavailable="zero endpoint")
    choices = ("pure", "mixed")
    fitted = {kind: assess(queries, {k: interpolate(v, selected[kind]["weights"]) for k, v in queries.items()})
              for kind in choices}
    target = "any_mix_ratio" if any_mix else "pooled_ratio"
    require(all(fitted[k][target] == selected[k]["ratio"] for k in choices), "endpoint mismatch")
    result = dict(keys=list(queries), arms=list(next(iter(queries.values()))), selected=selected, fitted=fitted)
    if len(queries) < 2:
        return dict(result, unavailable="no training complement")
    folds = {}
    held = {kind: {} for kind in choices}
    for k, row in queries.items():
        train = fit({name: q for name, q in queries.items() if name != k}, any_mix)
        if train is None:
            return dict(result, unavailable="zero training endpoint")
        fold = folds[k] = {}
        for kind in choices:
            locked = train[kind]["weights"]
            values = held[kind][k] = interpolate(row, locked)
            fold[kind] = dict(training=train[kind]["ratio"], weights=locked, expected=values)
    return dict(result, folds=folds, held_out={k: assess(queries, v) for k, v in held.items()})


def panel(job):
    keys = list(job["arms"]["main"]["normalized"])
    sides = {}
    for side, comparison in job["pricing"]["comparisons"].items():
        profile = comparison["profile"]
        observed = profile["events_items"] if profile else {}
        arms = [f"{name}-{side}" for name in SHARED]
        require(list(observed) == [k for k in keys if k not in comparison["excluded"]]
                and all(list(row) == arms for row in observed.values()), "wrong comparison family")
        sides[side] = observed
    paired, meeting = sides["paired"], sides["meeting"]
    sides["joint"] = {k: paired[k] | meeting[k] for k in keys if k in paired and k in meeting}
    return {side: dict(excluded=[k for k in keys if k not in rows], pooled=study(rows), any_mix=study(rows, True))
            for side, rows in sides.items()}


def report(folder):
    result = review.report(folder)
    require(not result["issues"], "unresolved v3 discrepancy")
    tags = [f"costs-crj467-price1-{m}" for m in ("ids", "http")]
    require(all(tag in result["campaigns"] for tag in tags), "missing either cost protocol")
    jobs = {tag: panel(result["campaigns"][tag]) for tag in tags}
    return exact(dict(format="crj-v3-price-risk-v1", plan_sha256=result["plan_sha256"],
                      packs_sha256={k: result["packs_sha256"][k] for k in jobs},
                      identical_counts=result["campaigns"][tags[0]]["pricing"] == result["campaigns"][tags[1]]["pricing"],
                      campaigns=jobs))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--verify", type=Path)
    args = parser.parse_args()
    raw = encoded(report(args.folder))
    if args.verify:
        require(args.verify.read_bytes() == raw, "price-risk report drift")
    else:
        sys.stdout.buffer.write(raw)
