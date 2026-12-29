"""Paired estimands fixed in the 468 registration. Receipt validity precedes all timing credit."""

from collections import defaultdict
from fractions import Fraction
import math
from statistics import geometric_mean, median

import protocol as p

COUNTERS = ("pso_hits", "pso_misses", "pso_reads", "pso_bytes", "pso_evictions")


def rank(values):
    ordered = sorted(values)
    return {f"p{q}": ordered[math.ceil(q*len(ordered)/100)-1] for q in (50, 95, 99)}


def assess(values):
    p.check(len(values) == p.BLOCKS and all(x > 0 for x in values), "incomplete contrast")
    cycles = [geometric_mean(values[i:i+4]) for i in range(0, p.BLOCKS, 4)]
    omit = [geometric_mean(cycles[:i]+cycles[i+1:]) for i in range(4)]
    # Compare products of exact rational pairs. Interactions can round to 1.0 even
    # when a cross product of four integer clocks is strictly greater than one.
    product = math.prod(values)
    direction = "higher" if product > 1 else "lower" if product < 1 else "equal"
    return dict(n=len(values), ratio=geometric_mean(values), median=float(median(values)),
                direction=direction, by_block=list(map(float, values)),
                omit_block=[geometric_mean(values[:i]+values[i+1:]) for i in range(p.BLOCKS)],
                wins=sum(v < 1 for v in values), losses=sum(v > 1 for v in values), ties=values.count(1),
                best=float(min(values)), worst=float(max(values)), cycles=cycles, omit_cycle=omit)


def diagnostic_pairs(rows):
    """One additive contrast per counter, including zeroes, for each sweep separately."""
    data = {(r["phase"], r["cache_mb"], r["panel"], r["role"], r["arm"]): r
            for r in rows if r["phase"] != "timed"}
    p.check(len(data) == 108, "diagnostic support")
    records = []
    for phase in ("before", "after"):
        for cap in p.CAPACITIES:
            for panel in p.PANELS:
                for role, roles in p.MEASURES.items():
                    for metric in COUNTERS:
                        counts = {arm: sum(data[phase, cap, panel, r, arm][metric] for r in roles)
                                  for arm in p.ARMS}
                        records.append(dict(phase=phase, cache_mb=cap, panel=panel, role=role, metric=metric,
                                            **counts, FO_minus_OO=counts["FO"]-counts["OO"]))
    return records


def paired_rows(rows):
    """Export in actual block and launch order, keeping the fixed FO/OO numerator."""
    timed = [r for r in rows if r["phase"] == "timed"]
    p.check(len(timed) == 864 and all(type(r["credit_ns"]) is int and r["credit_ns"] > 0 for r in timed),
            "timing support")
    pairs = []
    for i in range(0, len(timed), 6):
        row = timed[i]
        batch = timed[i:i+6]
        key = {k: row[k] for k in ("block", "cache_mb", "panel")}
        p.check(all(all(r[k] == v for k, v in key.items()) for r in batch)
                and batch[-1]["slot"] == row["slot"]+1, "incorrect pair boundary")
        obs = {(r["arm"], r["role"]): r for r in batch}
        p.check(len(obs) == 6, "incomplete pair")
        for measure, roles in p.MEASURES.items():
            ns = {a: sum(obs[a, role]["credit_ns"] for role in roles) for a in p.ARMS}
            pairs.append(dict(**key, measure=measure, first=row["arm"], first_slot=row["slot"],
                              second_slot=batch[-1]["slot"], **ns, FO_minus_OO=ns["FO"]-ns["OO"],
                              FO_over_OO=ns["FO"]/ns["OO"]))
    return pairs


def compare(pairs):
    grouped = defaultdict(list)
    for row in pairs:
        grouped[row["panel"], row["cache_mb"], row["measure"]].append(row)
    p.check(len(grouped) == 45, "cell support")
    contrasts, profiles, ratios = [], [], {}
    for (panel, cap, measure), group in sorted(grouped.items()):
        p.check([r["block"] for r in group] == list(range(p.BLOCKS)), "missing pair")
        key = dict(panel=panel, cache_mb=cap, measure=measure)
        series = [Fraction(r["FO"], r["OO"]) for r in group]
        ratios[panel, cap, measure] = series
        orders = {}
        totals = {}
        for arm in p.ARMS:
            ordered = [r["FO_over_OO"] for r in group if r["first"] == arm]
            p.check(len(ordered) == p.BLOCKS//2, "position imbalance")
            orders[arm] = dict(n=len(ordered), ratio=geometric_mean(ordered),
                               losses=sum(v > 1 for v in ordered))
            ns = [r[arm] for r in group]
            totals[arm] = sum(ns)
            profiles.append(dict(**key, arm=arm, n=len(ns), **rank(ns),
                                 service_qps=len(ns)*len(p.MEASURES[measure])*1e9/totals[arm]))
        contrasts.append(dict(**key, **assess(series), pooled=totals["FO"]/totals["OO"],
                              total_delta_ns=totals["FO"]-totals["OO"], first=orders))
    controls = []

    def comparison(top, bottom):
        series = [x/y for x, y in zip(ratios[top], ratios[bottom], strict=True)]
        return dict(numerator=top, denominator=bottom, **assess(series))

    for panel in p.PANELS:
        for hi, lo in zip(p.CAPACITIES[1:], p.CAPACITIES[:-1], strict=True):
            controls.append(comparison((panel, hi, "target"), (panel, lo, "target")))
    for cap in p.CAPACITIES:
        controls.append(comparison(("active", cap, "target"), ("bypass", cap, "target")))
        controls.append(comparison(("heldout", cap, "target"), ("active", cap, "target")))
    crossings = [comparison((panel, 164, measure), (panel, 162, measure))
                 for panel in p.PANELS for measure in p.MEASURES]
    return contrasts, profiles, controls, crossings


def hypotheses(contrasts, crossings):
    """Timing directions in cliff472. These comparisons never determine admission."""
    targets = {str(r["cache_mb"]): r for r in contrasts
               if r["panel"] == "active" and r["measure"] == "target"}
    targets["164/162"] = next(r for r in crossings if r["numerator"] == ("active", 164, "target"))
    return [dict(comparison=k, predicted=v, observed=targets[k]["direction"],
                 ratio=targets[k]["ratio"], correct=targets[k]["direction"] == v)
            for k, v in p.HYPOTHESES.items()]


def processes(workers):
    grouped = defaultdict(list)
    for worker in workers:
        if worker["phase"] == "timed":
            grouped[worker["panel"], worker["cache_mb"], worker["arm"]].append(worker)
    p.check(len(grouped) == 18, "process support")
    reports = []
    for (panel, cap, arm), group in sorted(grouped.items()):
        p.check(len(group) == p.BLOCKS, "worker cell")
        reports.append(dict(panel=panel, arm=arm, cache_mb=cap,
                            open_ns=rank([w["open_ns"] for w in group]), max_rss=max(w["rss"] for w in group),
                            elapsed_qps=3*len(group)*1e9/sum(w["elapsed_ns"] for w in group)))
    return reports
