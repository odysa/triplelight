"""Preserve all occurrence prices, work counters, denials and adverse comparisons."""
import argparse
from collections import Counter
import json
from pathlib import Path

from .expanding_checks import _Observer
from .expanding_panel import _data
from .hot_checks import certify
from .hot_join import solve
from .hot_shapes import bookends
from .two_ends import solve as frozen
from .two_ends_shapes import hubs, mixed


def run(name, n, data, expected, opt, *, wide=False):
    graph, left, right = data
    counts = len(left)+len(right)
    track = None
    arms = {}
    plans = ("adaptive", "capped", "static6") if wide else (
        "static2", "strict", "adaptive", "capped", "mixed", "static6", "adaptive6"
    )
    for plan in plans:
        width = 6 if plan.endswith("6") else 2
        budget = 8*counts if plan == "capped" else None
        observer = _Observer(graph)
        if plan.startswith("static"):
            trial = frozen(observer, left, right, compressed=True, layout="packed", width=width)
        else:
            margin = plan != "strict"
            trial = solve(observer, left, right, width=width, margin=margin,
                          suffix=plan == "mixed", budget=budget)
            certify(observer.log, trial, width, min(len(left), len(right)),
                    margin=margin, budget=budget)
        if track is None:
            track = observer.log
        if (observer.log != track or trial["count"] != expected or trial["paid"] != len(track)
                or opt is not None and not opt <= len(track) <= 2*opt):
            raise ArithmeticError(("inconsistent sequence", name, n, plan, trial))
        arms[plan] = trial
    result = dict(name=name, n=n, expected=expected, opt=opt, budget=8*counts,
                  cells=len(left)*len(right), arms=arms)
    if name == "bookends":
        fixed = arms.get("static2")
        result["static2_lower"] = n*(n-4)
        if (fixed and (fixed["labels"] != [0, 1] or fixed["calls"] < n*(n-4))
                or arms["adaptive"]["residual"] > n-1 or arms["capped"].get("overflow")):
            raise ArithmeticError("misaligned first two hubs")
    return result


def skew(n, *, wide=False):
    data = bookends(n)
    return run("bookends", n, data, sum(data[1].values())*sum(data[2].values()), 8*n, wide=wide)


def panel():
    root = Path(__file__).resolve().parents[3] / "results" / "crj-rectangle-proof"
    prior = json.loads((root / "expanding-panel.json").read_text())
    totals = {}
    for record in prior["trials"]:
        name, n = record["name"], record["n"]
        row = run(name, n, _data(name, n), record["count"], record["optimum"])
        yield row
        for plan, trial in row["arms"].items():
            tally = totals.setdefault(plan, Counter())
            base = row["arms"]["static6" if plan.endswith("6") else "static2"]["calls"]
            tally.update(fewer=trial["calls"] < base, more=trial["calls"] > base)
            tally.update({k: v for k, v in trial.items() if isinstance(v, int) and k != "count"})
    yield dict(panel_totals=totals)
    for n in (32, 64, 128, 256, 512):
        yield skew(n)
    for k in (2, 3, 6, 7):
        yield run(f"hubs{k}", 127, hubs(127, k), 127**2, 127*(k+5))
    for dense in (False, True):
        yield run("clustered" if dense else "sparse", 127,
                  mixed(127, dense=dense), 127**2, None)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wide", action="store_true")
    for row in ([skew(32768, wide=True)] if parser.parse_args().wide else panel()):
        print(json.dumps(row, sort_keys=True))
