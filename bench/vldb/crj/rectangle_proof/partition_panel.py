"""Aggregate owner-group controls and ordered positive family checks."""
import argparse
from collections import Counter
from functools import partial
import json
from pathlib import Path

from .expanding_checks import _Observer
from .front_panel import _digest
from .lane_panel import _data_for
from .partition_checks import audit, work
from .partition_cost import optimum
from .partition_join import always, empty, guard, scan, solve
from .partition_shapes import decoy, expected, prices, rivals, rivals_expected, rivals_prices
from .run_panel import Ordered, expected as padded_order
from .run_shapes import calls, padded, prices as padded_prices


def costs(reference):
    total = Counter()
    for raw, _, _, _ in reference:
        best = optimum(list(map(min, raw)))
        first = optimum([v[0] for v in raw])
        second = optimum([v[1] for v in raw])
        if best != min(first, second):
            raise ArithmeticError("invalid merged offer")
        total.update(first=first, support=second, oracle=best, positive=best > 0,
                     prefer_first=first < second, prefer_support=second < first)
    return total


PLANS = (("scan", "both", scan), ("empty", "both", empty), ("always", "both", always),
         ("first", "first", guard), ("support", "support", guard), ("guard", "both", guard))


def _panel(row, compressed):
    graph, a, b = _data_for(row)
    result = {}
    original = row["arms"]["race" if compressed else "fixed"]
    for name, choice, policy in PLANS:
        history, watch = [], _Observer(graph)
        trial = solve(watch, a, b, width=row["width"], compressed=compressed, choice=choice,
                      policy=policy, observe=history)
        work(trial, row["width"], min(len(a), len(b)), compressed, policy, 1+(choice == "both"))
        if (trial["count"] != original["count"] or trial["paid"] != original["paid"]
                or _digest(watch.log) != row["ordered_sha256"]):
            raise ArithmeticError("changed traversal")
        if policy is scan:
            reference = history
            if trial["calls"] != original["calls"]:
                raise ArithmeticError("changed baseline")
        audit(history, reference, choice, policy, Counter())
        result[name] = trial
    return dict(stopping=costs(reference), arms=result)


def panel():
    root = Path(__file__).resolve().parents[3]/"results"/"crj-rectangle-proof"
    totals, extra = {}, False
    for row in map(json.loads, (root/"run-panel.jsonl").read_text().splitlines()):
        if "totals" in row:
            yield dict(totals=totals)
            extra = True
            continue
        record = dict(name=row["name"], n=row["n"], width=row["width"], cells=row["cells"],
                      ordered_sha256=row["ordered_sha256"])
        for label in ("fixed", "runs"):
            data = _panel(row, compressed=label == "runs")
            record[label] = data
            if extra:
                continue
            group = totals.setdefault(label, dict(stopping=Counter(), arms={}))
            group["stopping"].update(data["stopping"])
            for name, trial in data["arms"].items():
                s = group["arms"].setdefault(name, Counter())
                baseline = data["arms"]["scan"]["calls"]
                s.update(fewer=trial["calls"] < baseline, more=trial["calls"] > baseline)
                s.update({k: v for k, v in trial.items() if type(v) is int and k != "count"})
        yield record


def _model(name, n, k):
    if name in ("grouped", "striped"):
        striped = name == "striped"
        data = padded(n, k, striped=striped)
        formula = calls(n, k, striped)
        events, optimum = padded_prices(n, k)
        prediction = dict(scan=formula["jump"], first=3*n-2+n//k)
        return data, partial(padded_order, n, k, striped), events, optimum, k-1, prediction
    if name == "decoy":
        p = prices(n, k)
        prediction = dict(scan=p["scan"], first=p["guard"])
        return decoy(n, k), partial(expected, n, k), p["events"], p["optimum"], k-1, prediction
    first = name == "favor_first"
    data = rivals(n, k, first=first)
    events, optimum = rivals_prices(n, k, first)
    return data, partial(rivals_expected, n, k, first), events, optimum, 0, {}


def family(name, n, k, *, wide=False):
    (graph, a, b), stream, events, optimum, width, prediction = _model(name, n, k)
    results = {}
    plans = PLANS[-1:] if wide else PLANS[:2]+PLANS[3:]
    for variant, choice, policy in plans:
        watch = Ordered(graph, stream())
        trial = solve(watch, a, b, guard_fraction=(0, 1), width=width, choice=choice, policy=policy)
        work(trial, width, n, True, policy, 1+(choice == "both"))
        if trial["count"] != n**2 or trial["paid"] != events or not optimum <= events <= 2*optimum:
            raise ArithmeticError("family price")
        if variant in prediction and trial["calls"] != prediction[variant]:
            raise ArithmeticError(("formula", name, variant, prediction, trial))
        digest = watch.digest()
        results[variant] = trial
    if not wide and name == "decoy":
        watch = Ordered(graph, stream())
        old = solve(watch, a, b, guard_fraction=(0, 1), width=width, choice="first", policy=empty)
        if (old["calls"] != prices(n, k)["empty"] or old["count"] != n**2
                or watch.digest() != digest):
            raise ArithmeticError("canonical owner remains uncovered")
        results["first_empty"] = old
    return dict(name=name, n=n, k=k, width=width, cells=n*n, events=events, optimum=optimum,
                formula=prediction, ordered_sha256=digest, arms=results)


def families(wide):
    for n in ((32768,) if wide else (127, 384, 1200)):
        for k in ((3,) if wide else (3, 7)):
            for name in ("grouped", "striped", "decoy", "favor_first", "favor_support"):
                yield family(name, n, k, wide=wide)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--families", action="store_true")
    group.add_argument("--wide", action="store_true")
    args = parser.parse_args()
    cases = families(args.wide) if args.families or args.wide else panel()
    for record in cases:
        print(json.dumps(record, sort_keys=True), flush=True)
