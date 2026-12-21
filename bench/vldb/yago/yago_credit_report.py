"""Audit every credited plan, interval, reference count, counter and directional regression."""
import argparse
from fractions import Fraction
import json
from pathlib import Path

from yago_anchor import index
from yago_credit import ORDERS, PAID, RATES, check_cost, schedules
from yago_family import read, save
from yago_marker_report import report as marker_report
from yago_source import require
from oracle.credit_bound import SIZES, oblivious, stress, verify


def validate(row, paid):
    require(all(row[k] == paid[k] for k in ("group", "label", "nt")), "different query or input")
    profile = paid["profile"]
    require(row["answer"] == profile["answer"], "different typed count target")
    costs = row["prices"]
    fixed = row["fixed_only"]
    require(fixed["fixed"] + fixed["remainder"] == row["answer"], "fixed-only count")
    require(costs[0]["cost"] <= fixed["cost"] <= paid["costs"]["direct"], "wrong fixed-only price")
    require(fixed["cost"] <= fixed["work"] <= 2 * fixed["cost"], "wrong fixed-only work")
    require(fixed["fixed"] == row["runs"]["credit"]["plain"]["fixed_count"], "different direct credit")
    if not paid["target_marker"]:
        require(not fixed["fixed"] and fixed["work"] == paid["runs"]["direct"]["plain"]["work"],
                "absent fixed-target ablation changed baseline")
    stops = [item["shared"] for item in costs]
    require(stops[0] == 0 and stops == sorted(set(stops)), "wrong shared breakpoints")
    require(costs[0]["cost"] <= paid["costs"]["marker"], "factor witness lost")
    for item in costs:
        require(len(item["reverse"]) == profile["targets"], "missing target price")
        require(item["cost"] == item["shared"] + item["forward"] + sum(item["reverse"]), "bad allocation")
    plans = row["runs"]
    require(plans.keys() == {n for n, *_ in schedules()}, "incomplete rates")
    bound = min(profile["sources"], profile["targets"] - int(paid["target_marker"]))
    for name, rate, _, lead in schedules():
        require(plans[name].keys() == set(ORDERS), "missing matching control")
        for order in ORDERS:
            trial = plans[name][order]
            check_cost(trial, costs, rate, row["answer"])
            require(trial["matched"] <= min(profile["sources"], profile["targets"]), "matching size")
            require(order == "matched" or not trial["matched"], "unexpected warm matching")
            require(trial["prepaid"] <= (bound * rate if lead else 0), "invalid lead")
            require(trial["shared_steps"] <= max(trial["prepaid"], (trial["paired_rounds"] + 1) * rate),
                    "excess shared events")


def work(row, mode, order):
    return row["runs"][mode][order]["work"]


def quantiles(values):
    values = sorted(values)
    return [str(values[(len(values) * p - 1) // 100]) for p in (50, 95, 99, 100)]


def summarize(rows):
    results = {}
    for mode, rate, _, _ in schedules():
        orders = {}
        for order in ORDERS:
            cost = [work(row, mode, order) for row in rows]
            base = [work(row, "credit", order) for row in rows]
            change = [x - y for x, y in zip(cost, base)]
            ratio = []
            for row, total in zip(rows, cost):
                options = row["prices"] if rate else row["prices"][:1]
                ratio.append(Fraction(total, min(item["cost"] for item in options)))
            orders[order] = dict(events=sum(cost), saves=sum(x < 0 for x in change), ties=change.count(0),
                                 losses=sum(x > 0 for x in change), ratios=quantiles(ratio))
        results[mode] = orders
    return dict(cases=len(rows), fixed_only={k: sum(row["fixed_only"][k] for row in rows)
                                           for k in ("fixed", "work", "cost")},
                credit=sum(row["prices"][0]["cost"] for row in rows),
                shared=sum(min(opt["cost"] for opt in row["prices"]) for row in rows),
                cuts=sum(len(row["prices"]) for row in rows), runs=results)


def report(folder):
    marker_report(PAID)
    paid = index(PAID / "profiles.jsonl")
    data = index(folder / "credit.jsonl")
    require(list(data) == list(paid), "wrong probe sequence")
    for name, row in data.items():
        validate(row, paid[name])
    rows = list(data.values())
    regressions = {}
    for mode, *_ in schedules():
        for order in ORDERS:
            key = f"{mode}-{order}"
            regressions[key] = {row["label"]: extra for row in rows
                                if (extra := work(row, mode, order) - work(row, "credit", order)) > 0}
    by_group = {key: summarize([row for row in rows if row["group"] == key])
                for key in ("classes", "original", "subsequent")}
    return dict(quantiles=[50, 95, 99, 100], aggregate=summarize(rows), groups=by_group,
                regression_events=regressions)


def verify_bounds(folder):
    expected = [dict(deterministic=verify(n), oblivious=oblivious(3 * n)) for n in SIZES]
    data = list(map(json.loads, (folder / "bound.jsonl").read_bytes().splitlines()))
    require(data == expected, "hidden-instance receipts differ")
    return [stress(n, rate) for n in (48, 192) for rate in RATES]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--save", action="store_true")
    args = parser.parse_args()
    for filename, data in [("summary.json", report(args.output)), ("rates.json", verify_bounds(args.output))]:
        path = args.output / filename
        if args.save:
            save(path, data)
        else:
            require(read(path) == data, "report mismatch")
