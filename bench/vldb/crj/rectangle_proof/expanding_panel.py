"""Compare matched probes and growing cuts on the fixed weighted shape panel."""
import argparse
from collections import Counter
from dataclasses import asdict
import json
from pathlib import Path

from .activation_shapes import shape
from .expanding import solve
from .layer_checks import verify
from .rent_units import SHAPES, fixture as weighted
from .transfer_units import NAMES, fixture as history
from .window_units import chains


def _data(name, n):
    if name.startswith("depth"):
        graph, (a, b) = chains(n, int(name[5:]), False)
        return graph, {x: i % 3 + 1 for i, x in enumerate(a)}, {x: i % 5 + 1 for i, x in enumerate(b)}
    if name in NAMES or name in SHAPES:
        return (history if name in NAMES else weighted)(name, n)[:3]
    (graph, a, b), _ = shape(name, n)
    return graph, dict(a), dict(b)


def _chain(n, d, trial):
    if n < max(3, 2*d-7):
        return None
    excess = 4*d + 2*min(d-1, 2)
    base = 2*n + 8*d*n - excess
    k = ((16*d-2)*n + excess + 24*d-1) // (24*d)
    ordinary = 2*n + 8*d*k - excess
    speculative = 4*d*(n-k)
    if ((trial.switch or n) != k or trial.early != speculative or trial.common != ordinary
            or trial.paid != ordinary + speculative or 6*trial.paid - 5*base not in range(24*d)
            or 2*trial.calls > 3*trial.paid + 2*n):
        raise ArithmeticError(("chain price failed", n, d, trial))
    return base


def _profile(row):
    name, n = row["name"], row["n"]
    graph, left, right = _data(name, n)
    old = row["arms"]["probe"]["paid"]
    target, optimum = row["count"], row["optimum"]
    output = dict(name=name, n=n, count=target, optimum=optimum, probe=old,
                  guarded=row["arms"]["guarded"]["paid"], cells=len(left)*len(right))
    for strategy, guard in (("ordinary", (0, 1)), ("expanding", (1, 4))):
        trial = solve(graph, left, right, guard=guard)
        reverse = solve(graph, right, left, inverse=True, guard=guard)
        verify(trial.price, optimum)
        low, high = sorted((old, trial.paid))
        if (trial.count != target or reverse != trial or not optimum <= trial.paid <= 2 * optimum
                or trial.early > trial.planned or 4*trial.planned > trial.common
                or high-low > min(trial.early, low-trial.common) or 5*high > 6*low
                or strategy == "ordinary" and old != trial.paid):
            raise ArithmeticError((name, n, strategy, trial, target, optimum))
        if name.startswith("depth") and guard[0]:
            predicted = _chain(n, int(name[5:]), trial)
            if predicted is not None and old != predicted:
                raise ArithmeticError("wrong ordinary chain price")
        if name == "split" and trial.calls < n * (n // 2):
            raise ArithmeticError("single-witness obstruction absent")
        output[strategy] = asdict(trial)
    return output


def _tight():
    rows = []
    for i in range(8):
        n = 20 + 36*i
        graph, left, right = _data("depth3", n)
        run = solve(graph, left, right)
        base = _chain(n, 3, run)
        if base * 5 != run.paid * 6 or run.count != sum(left.values()) * sum(right.values()):
            raise ArithmeticError("missed sharp savings")
        rows.append(dict(n=n, ordinary=base, expanding=run.paid, switch=run.switch))
    return rows


def panel():
    results = Path(__file__).resolve().parents[3] / "results" / "crj-rectangle-proof"
    expected = json.loads((results / "center-panel.json").read_text())
    cases = [_profile(row) for row in expected["cases"]]
    tallies = {}
    for strategy in ("ordinary", "expanding"):
        records = Counter()
        for case in cases:
            z = case[strategy]
            price = z["paid"]
            records.update(
                events=price, calls=z["calls"], omitted=z["omitted"], closed=z["closed_pairs"],
                lower=price < case["probe"], higher=price > case["probe"],
                guarded_improved=price < case["guarded"], guarded_worsened=price > case["guarded"],
                optimal=price == case["optimum"], cost_certified=z["price"]["combined"] == case["optimum"],
                deferred=z["deferred"], activated=z["switch"] is not None,
            )
        tallies[strategy] = records
    return dict(coverage="forward with separate transposed replay", totals=tallies, trials=cases,
                tight_depth_three=_tight())


def wide():
    n, d = 32768, 2
    graph, left, right = _data("depth2", n)
    run = solve(graph, left, right)
    opt = (4*d + 2)*n
    verify(run.price, opt)
    base = _chain(n, d, run)
    if run.count != sum(left.values()) * sum(right.values()):
        raise ArithmeticError("wrong weighted scalar")
    return dict(n=n, d=d, cells=n*n, edges=(2*d+2)*n, oracle=opt, paired_formula=base,
                expanding=asdict(run))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wide", action="store_true")
    print(json.dumps(wide() if parser.parse_args().wide else panel(), indent=2, sort_keys=True))
