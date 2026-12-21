"""Price the common-owner union without expanding a product or enumerating graph paths."""
import argparse
from collections import Counter
import json
from pathlib import Path

from .disagreement_join import solve
from .disagreement_shapes import crossed, expected, prices, wire, wire_prices
from .expanding_checks import _Observer
from .front_panel import _digest
from .lane_panel import _data_for
from .partition_checks import work
from .partition_join import guard, solve as partition
from .run_panel import Ordered


MODES = ("fixed", "move", "defer", "low", "high", "toggle", "mirror")


def run(mode, g, a, b, **kwargs):
    degree = 1 if mode == "one" else None
    result = solve(g, a, b, mode="fixed" if degree else mode, degree=degree, **kwargs)
    work(result, kwargs.get("width", 2), min(len(a), len(b)), kwargs.get("compressed", True),
         guard, 1)
    s = Counter(result)
    if (s["incoming"] > s["sorted_ranks"]+s["cross_scans"]
            or degree and s["degree"] > degree
            or mode in ("defer", "move") and s["incoming"] > s["sorted_ranks"]
            or mode in ("low", "high") and s["post_scans"] != s["cross_scans"]):
        raise ArithmeticError("unpaid arc work")
    return result


def consistent(results):
    same = ("count", "paid", "calls", "strip_charge", "sorted_ranks", "stamp_scans",
            "raw_scans", "arcs", "disagreements", "duplicate_hits")
    by_mode = {k: Counter(results[k]) for k in MODES if k in results}
    for key in same:
        if len({v[key] for v in by_mode.values()}) != 1:
            raise ArithmeticError(("orientation changed demand", key))
    low, high = by_mode["low"], by_mode["high"]
    mirror, toggle = by_mode["mirror"], by_mode["toggle"]
    oracle = mirror["binary_opt"]
    fair = mirror["cross_scans"]+toggle["cross_scans"]
    if (oracle != high["binary_opt"] or oracle != low["binary_opt"]
            or fair != low["cross_scans"]+high["cross_scans"] or fair > 3*oracle
            or by_mode["defer"]["cross_scans"] > 2*oracle):
        raise ArithmeticError("wrong dynamic budget")
    return dict(optimum=oracle, fair_twice=fair)


def panel():
    root = Path(__file__).resolve().parents[3]/"results"/"crj-rectangle-proof"
    totals, extra = {}, False
    for row in map(json.loads, (root/"partition-panel.jsonl").read_text().splitlines()):
        if "totals" in row:
            yield dict(totals=totals)
            extra = True
            continue
        graph, a, b = _data_for(row)
        output = {k: row[k] for k in ("name", "n", "cells", "width", "ordered_sha256")}
        for key in ("fixed", "runs"):
            baseline = row[key]["arms"]["guard"]
            plans = {}
            for mode in (*MODES, "one"):
                watcher = _Observer(graph)
                trial = run(mode, watcher, a, b, width=row["width"], compressed=key == "runs")
                if (trial["count"] != baseline["count"] or trial["paid"] != baseline["paid"]
                        or _digest(watcher.log) != row["ordered_sha256"]):
                    raise ArithmeticError("paid chronology changed")
                plans[mode] = trial
                if not extra:
                    tally = totals.setdefault(key, {}).setdefault(mode, Counter())
                    tally.update(fewer=trial["calls"] < baseline["calls"],
                                 more=trial["calls"] > baseline["calls"])
                    tally.update({k: v for k, v in trial.items() if type(v) is int and k != "count"})
            output[key] = dict(prior=baseline["calls"], arms=plans, **consistent(plans))
        yield output


def bundled(n, wide):
    graph, a, b = crossed(n)
    events, optimum = prices(n)
    plans = {}
    controls = MODES[2:] if wide else ("first", "support", "both", *MODES, "one")
    for mode in controls:
        watcher = Ordered(graph, expected(n))
        if mode in ("first", "support", "both"):
            result = partition(watcher, a, b, choice=mode, width=0, guard_fraction=(0, 1))
        else:
            result = run(mode, watcher, a, b, width=0, guard_fraction=(0, 1))
        if result["count"] != n*n or result["paid"] != events or not optimum <= events <= 2*optimum:
            raise ArithmeticError("failed crossing")
        digest = watcher.digest()
        plans[mode] = result
    return dict(n=n, cells=n*n, events=events, event_optimum=optimum, ordered_sha256=digest,
                arms=plans, **consistent(plans))


def binary(word):
    graph, a, b = wire(word)
    paid, optimum, count = wire_prices(word)
    arms = {}
    for mode in MODES:
        watcher = _Observer(graph)
        result = run(mode, watcher, a, b, width=0, guard_fraction=(0, 1))
        digest = _digest(watcher.log)
        if (result["paid"] != paid or result["count"] != count or not optimum <= paid <= 2*optimum
                or arms and digest != previous):
            raise ArithmeticError("binary transfer changed paid demand")
        previous = digest
        arms[mode] = result
    info = consistent(arms)
    return dict(word=word, ordered_sha256=digest, event_optimum=optimum, arms=arms, **info)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--crossed", action="store_true")
    group.add_argument("--wide", action="store_true")
    group.add_argument("--binary", action="store_true")
    args = parser.parse_args()
    if args.binary:
        cases = (binary(w) for w in ("hh", "hd", "hd"*64, "b"*128, "h"*128, "0bdhd"*32))
    elif args.wide or args.crossed:
        cases = (bundled(n, args.wide) for n in ((32768,) if args.wide else (24, 127, 384, 1200)))
    else:
        cases = panel()
    for row in cases:
        print(json.dumps(row, sort_keys=True), flush=True)


if __name__ == "__main__":
    main()
