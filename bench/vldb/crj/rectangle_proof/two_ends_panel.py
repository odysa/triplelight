"""Per-arm calls, paid events, lookup counters and independent wide checks."""
import argparse
from collections import Counter
import json
from pathlib import Path

from .expanding_checks import _Observer
from .expanding_panel import _data
from .two_ends import solve
from .two_ends_checks import ARMS, options
from .two_ends_shapes import hubs, mixed


def chain(n, d, trial):
    """The threshold concerns the full graph width, even on small common squares."""
    if n < max(3, 2*d-7):
        return
    e = 4*d + 2*min(d-1, 2)
    k = ((16*d-2)*n - 16*d + e + 24*d-1)//(24*d)
    common = 2*n + 8*d*k - e
    base = 2*n + 8*d*n - e
    slack = common - 16*d*(n-k-1)
    early = 4*d*(n-k-1) + min(4*d, 2*(slack//8))
    forecast = ((16*d-2)*n + e + 24*d-1)//(24*d)
    if (not 0 <= slack < 24*d or trial["cut"] != k or trial["common"] != common
            or trial["early"] != early or base != trial["paid"] + early
            or not 0 <= 6*trial["paid"]-5*base <= 8*d+6 or early < 4*d*(n-forecast)):
        raise ArithmeticError(("price formula mismatch", n, d, trial))
    return base


def _row(name, n, data, expected, *, base=None, optimum=None, forecast=None, arms=None):
    graph, left, right = data
    track = None
    results = {}
    if base is None:
        base = solve(*data, guard=(0, 1), width=0)["paid"]
    for arm in arms or ARMS:
        observer = _Observer(graph)
        trial = solve(observer, left, right, **options(arm))
        if track is None:
            track = observer.log
        low, high = sorted((base, trial["paid"]))
        if (observer.log != track or trial["count"] != expected or trial["paid"] != len(track)
                or optimum is not None and not optimum <= low <= high <= 2*optimum
                or trial["early"]*4 > trial["common"] or 5*high > 6*low
                or high-low > min(low-trial["common"], trial["early"])):
            raise ArithmeticError(("incorrect control", arm, name, n, trial))
        if name.startswith("depth"):
            chain(n, int(name[5:]), trial)
        results[arm] = trial
    return dict(name=name, n=n, expected=expected, cells=len(left)*len(right),
                ordinary=base, forecast=forecast, opt=optimum, arms=results)


def _chains():
    totals = Counter()
    for d in range(1, 25):
        start = max(3, 2*d-7)
        for n in (*range(start, start+19), 128):
            data = _data(f"depth{d}", n)
            trial = solve(*data, **options("cross"))
            base = chain(n, d, trial)
            total = sum(data[1].values()) * sum(data[2].values())
            if trial["count"] != total or trial.get("overflow"):
                raise ArithmeticError("private chain")
            totals.update(cases=1, endpoint=6*trial["paid"] == 5*base,
                          saved=base-trial["paid"], interrupted=trial["paused"] > 0)
    return totals


def panel():
    root = Path(__file__).resolve().parents[3] / "results" / "crj-rectangle-proof"
    prior = json.loads((root / "expanding-panel.json").read_text())
    totals = {name: Counter() for name in ARMS}
    for record in prior["trials"]:
        n, name = record["n"], record["name"]
        row = _row(name, n, _data(name, n), record["count"], base=record["probe"],
                   optimum=record["optimum"], forecast=record["expanding"]["paid"])
        yield row
        for arm, trial in row["arms"].items():
            bill = totals[arm]
            paid = trial["paid"]
            bill.update(lower=paid < row["ordinary"], higher=paid > row["ordinary"],
                        beats_forecast=paid < row["forecast"], loses_forecast=paid > row["forecast"])
            bill.update({k: v for k, v in trial.items() if isinstance(v, int) and k != "count"})
    yield dict(panel_totals=totals, chains=_chains())
    for n in (5, 17, 33, 127):
        for dense in (False, True):
            name = "clustered" if dense else "sparse"
            data = mixed(n, dense=dense)
            row = _row(name, n, data, n*n)
            baseline = solve(*data, width=0, guard=(0, 1), suffix=True)
            if baseline["calls"] != 2*n-1 or baseline["paid"] != (2*n*n if dense else 8*n):
                raise ArithmeticError("ordinary suffix")
            row["ordinary_suffix"] = baseline
            yield row
    for k in (2, 3, 6, 7):
        yield _row(f"hubs{k}", 127, hubs(127, k), 127**2, optimum=127*(k+5))


def wide():
    n = 32768
    for name, data, base, opt in (
        ("depth2", _data("depth2", n), 18*n-10, 10*n),
        ("hubs2", hubs(n, 2), None, 7*n),
    ):
        graph, left, right = data
        track = None
        results = {}
        for arm in ("cross", "packed"):
            observer = _Observer(graph)
            run = solve(observer, left, right, **options(arm))
            if track is None:
                track = observer.log
            value = sum(left.values()) * sum(right.values())
            if (observer.log != track or run["paid"] != len(track) or run["count"] != value
                    or not opt <= run["paid"] <= 2*opt or run.get("overflow")
                    or run["calls"] > n + 5*run["paid"]//2):
                raise ArithmeticError(("wide replay", name, run))
            if name == "depth2":
                chain(n, 2, run)
            results[arm] = run
        yield dict(n=n, name=name, cells=n*n, optimum=opt, ordinary_formula=base, arms=results)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wide", action="store_true")
    for row in (wide() if parser.parse_args().wide else panel()):
        print(json.dumps(row, sort_keys=True))
