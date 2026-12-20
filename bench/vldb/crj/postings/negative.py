"""Compare observed-edge certificates against the independently computed optima."""
import argparse
from collections import Counter
from itertools import product
import json

from ..oracle.graph import Graph
from .balanced import predict, replay as balanced
from .closure import Observed
from .exhaustive import DEMANDS, brute
from .mixed import ALPHAS
from .model import Prices
from .report import RESULTS, lines

PRICES = ((1, 0), (0, 1), *((a, 1) for a in ALPHAS))


def screen(view, solver=None):
    lengths, visits, incomplete = view.private(True)
    baseline = view.cut(view.private(False)[0], 0, 1, solver)["lower"]
    costs = {f"{a},{b}": view.cut(lengths, a, b, solver) for a, b in PRICES}
    packing = view.verify(view.packing())
    return dict(edges=len(view.edges), vertices=len(view.vertices), negatives=len(view.negative),
                visits=visits, incomplete=incomplete, seen_lower=baseline, packing=packing, costs=costs)


def replay(graph, obj, *, solver, **_):
    view = Observed()
    record = balanced(graph, obj, observer=view)
    record["closure"] = screen(view, solver)
    return record


def report(folder):
    baseline = lines(folder / "balanced" / "wdbench.jsonl")
    unit = lines(folder / "wdbench.jsonl")
    mixed = lines(folder / "mixed" / "wdbench.jsonl")
    rows = lines(folder / "closure" / "wdbench.jsonl")
    ref = {(r["id"], r["model"], r["alpha"]): r["bound"]["lower"] for r in mixed}
    totals = {}
    for row, old, plain in zip(rows, baseline, unit, strict=True):
        data = row.pop("closure")
        key, model = row["id"], row["model"]
        if (row != old or (key, model) != (plain["id"], plain["model"])
                or data["visits"] > row["union"]["events"]
                or data["negatives"] > row["pairs"] - row["positive"]
                or data["edges"] > row["union"]["edge_items"]):
            raise ValueError("incorrect replay or closure cardinalities")
        bounds = data["costs"]
        packing = data["packing"]
        if (not 0 <= packing["support"] <= min(2*data["vertices"], packing["lower"])
                or not packing["lower"] <= bounds["1,0"]["lower"]
                or not 0 <= data["seen_lower"] <= bounds["0,1"]["lower"]):
            raise ValueError("inconsistent observed-edge certificates")
        summary = totals.setdefault(model, dict(costs={}, packing=0, support=0, seen=0))
        summary["packing"] += packing["lower"]
        summary["support"] += packing["support"]
        summary["seen"] += data["seen_lower"]
        for a, b in PRICES:
            target = ref[key, model, a] if a*b else plain["prefix_opt"] if b else plain["bound"]["lower"]
            price = f"{a},{b}"
            estimate = bounds[price]["lower"]
            independent = a*bounds["1,0"]["lower"] + b*bounds["0,1"]["lower"]
            if not 0 <= independent <= estimate <= target:
                raise ValueError("closure cost outside the certified interval")
            summary["costs"].setdefault(price, Counter()).update(cases=1, lower=estimate, optimum=target)
    return totals


def exhaustive():
    cases = comparisons = 0
    arcs = list(product(range(3), repeat=2))
    for mask in range(1 << len(arcs)):
        graph = Graph(range(3), [e for i, e in enumerate(arcs) if mask >> i & 1])
        for inverse in (False, True):
            controls = {f"{a},{b}": brute(graph, inverse, Prices(alpha=a, beta=b))[0] for a, b in PRICES}
            for plus, meeting in product((False, True), repeat=2):
                observation = Observed()
                predict(graph, DEMANDS, plus, inverse, meeting, audit=observation)
                info = screen(observation)
                if (info["packing"]["lower"] > info["costs"]["1,0"]["lower"]
                        or info["seen_lower"] > info["costs"]["0,1"]["lower"]):
                    raise ArithmeticError("inconsistent packing or frontier estimate")
                for price, row in info["costs"].items():
                    if row["lower"] > controls[price][plus, meeting]:
                        raise ArithmeticError("closure exceeds enumerated optimum")
                    comparisons += 1
                cases += 1
    return dict(cases=cases, comparisons=comparisons, discrepancies=0)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exhaustive", action="store_true")
    print(json.dumps(exhaustive() if parser.parse_args().exhaustive else report(RESULTS),
                     indent=2, sort_keys=True))
