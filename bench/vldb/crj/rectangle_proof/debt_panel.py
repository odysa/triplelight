"""Reproducible weighted workloads for paid-prefix replay and active controls."""
import argparse
from collections import Counter
from itertools import product
import json
from pathlib import Path
import random

from .debt_bfs import PLANS, solve
from .expanding_panel import _data
from .walks import Snapshot


def generated(count):
    rng = random.Random(7)
    for _ in range(count):
        n = rng.randrange(5, 21)
        m = rng.randrange(4, min(11, n))
        edges = sorted(rng.sample(list(product(range(n), repeat=2)), rng.randrange(n//2, 2*n+1)))
        left = dict.fromkeys(sorted(rng.sample(range(n), m)), 1)
        right = dict.fromkeys(sorted(rng.sample(range(n), m)), 1)
        yield Snapshot(range(n), edges), left, right


def adversarial(count=20000):
    print("index", *PLANS, "opening", "inserted", "complete_refund", "partial_refund", sep="\t")
    for i, (graph, left, right) in enumerate(generated(count)):
        closure = graph.closure(left, True, False)
        expected = sum(t in closure[s] for s in left for t in right)
        rows = [solve(graph, left, right, plan=name) for name in PLANS]
        base = rows[0]["paid"]
        for row in rows:
            now = row["paid"]
            if row["count"] != expected or 5*max(base, now) > 6*min(base, now):
                raise ArithmeticError((i, row))
        advanced = rows[PLANS.index("prices")]["control"]
        print(i, *(r["paid"] for r in rows),
              *(advanced.get(k, 0) for k in ("opening", "inserted", "complete_refund", "partial_refund")),
              sep="\t")


def panel():
    base_dir = Path(__file__).resolve().parents[3] / "results" / "crj-rectangle-proof"
    info = json.loads((base_dir / "center-panel.json").read_text())
    controls = []
    totals = {k: Counter() for k in PLANS}
    for case in info["cases"]:
        graph, left, right = _data(case["name"], case["n"])
        base, opt = case["arms"]["probe"]["paid"], case["optimum"]
        for backward in (False, True):
            runs = {}
            for plan in PLANS:
                trial = solve(graph, left, right, plan=plan, backward=backward)
                now = trial["paid"]
                if (trial["count"] != case["count"] or not opt <= now <= 2 * opt
                        or plan == "probe" and now != base or 5*max(base, now) > 6*min(base, now)):
                    raise ArithmeticError((case["name"], case["n"], plan, trial))
                summary = totals[plan]
                summary.update(events=now, saved=now < base, higher=now > base)
                for key in ("work", "control", "replay", "prices", "round_tags"):
                    summary.update({f"{key}_{name}": value for name, value in trial.get(key, {}).items()})
                runs[plan] = trial
            controls.append(dict(name=case["name"], n=case["n"], backward=backward, runs=runs))
    return dict(trials=controls, totals=totals)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--random", action="store_true", help="emit all sampled event-price rows")
    if parser.parse_args().random:
        adversarial()
    else:
        report = panel()
        for row in report["trials"]:
            print(json.dumps(row, sort_keys=True))
        print(json.dumps({"totals": report["totals"]}, sort_keys=True))
