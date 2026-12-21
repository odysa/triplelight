"""Verify all prior and new marker receipts and retain paired regressions."""
import argparse
from fractions import Fraction
import json
from pathlib import Path

from yago_anchor import ARMS, index
from yago_family import probes_at, read, save
from yago_oracle import count
from yago_scope import PREVIOUS, groups, policy
from yago_source import require
from yago_suite import reconcile

ORDERS = ("plain", "matched")
CONTROLS = {"marker": "direct", "first_marker": "first", "two_marker": "two"}


def validate(row):
    baseline = row["profile"]
    costs, runs = row["costs"], row["runs"]
    budget = min(baseline["forward"], baseline["reverse"])
    require(costs["direct"] == baseline["optimum"] <= budget, "wrong direct model")
    require(costs["first"] == baseline["optimum_label"] <= costs["direct"], "wrong first label model")
    require(costs["marker"] <= costs["direct"], "marker increased optimal cost")
    for trial in row["stream"].values():
        require(costs["marker"] <= trial["events"] <= 2 * costs["marker"], "wrong stream cost")
    if row["group"] == "classes":
        require(costs.keys() == {"direct", "first", "marker"} and "sweep" not in row, "class rule")
    else:
        require(costs.keys() == ARMS.keys() | {"all"} == row["sweep"].keys(), "sibling scope")
        require(costs["all"] <= costs["two_marker"] <= costs["two"] <= costs["first"], "exterior nesting")
        require(costs["two_marker"] <= costs["first_marker"] <= min(costs["first"], costs["marker"]),
                "marker nesting")
        for key, trial in row["sweep"].items():
            require(len(trial["reverse"]) == baseline["targets"] == 2, "wrong number of targets")
            require(sum(trial["reverse"]) + trial["forward"] == trial["cost"] == costs[key], "sweep cost")
            require(trial["levels"] == baseline["forward"], "wrong compressed levels")
            if costs[key] < budget:
                require(min(trial["forward"], sum(trial["reverse"])) > 0, "directional strict optimum")
    require(runs.keys() == costs.keys() - {"all"}, "missing replay")
    for key, modes in runs.items():
        require(modes.keys() == set(ORDERS), "missing matching ablation")
        for order, trial in modes.items():
            require(0 <= trial["bulk"] <= trial["count"] == baseline["answer"], "wrong count")
            require(costs[key] <= trial["work"] <= 2 * costs[key], "wrong work")
            expected = min(baseline["sources"], baseline["targets"]) if order == "matched" else 0
            require(trial["matching"] == expected, "wrong matching policy")
            if baseline["targets"] == 2:
                require(len(trial["reverse"]) == 2 and 2 * sum(trial["reverse"]) == trial["work"],
                        "wrong online lengths")


def compare(rows, key, order):
    control = CONTROLS.get(key, "direct")
    ratios, regressions = [], {}
    total = gains = ties = 0
    for row in rows:
        new = row["runs"][key][order]["work"]
        old = row["runs"][control][order]["work"]
        if new > old:
            regressions[row["label"]] = new - old
        total += new
        gains += new < old
        ties += new == old
        ratios.append(Fraction(new, row["costs"][key]))
    ratios.sort()
    quantiles = {str(p): str(ratios[(len(rows) * p - 1) // 100]) for p in (50, 95, 99, 100)}
    return dict(control=control, work=total, saves=gains, ties=ties, regression_events=regressions,
                work_per_optimum=quantiles)


def summarize(rows):
    for row in rows:
        validate(row)
    summary = {}
    for key in rows[0]["costs"]:
        costs = [row["costs"][key] for row in rows]
        total = dict(cost=sum(costs), strict_mixed=sum(best < min(row["profile"][side]
                                                                  for side in ("forward", "reverse"))
                                                       for row, best in zip(rows, costs)))
        if "all" in rows[0]["costs"]:
            total["full_ties"] = sum(row["costs"]["all"] == best for row, best in zip(rows, costs))
        if key != "all":
            total.update({order: compare(rows, key, order) for order in ORDERS})
        summary[key] = total
    return summary


def report(output):
    graph = read(PREVIOUS.parent / "system-yago-v1/manifest.json")["graphs"]["compact"]
    scope = policy(output)
    require(read(output / "protocol.json") == scope, "protocol changed")
    records = index(output / "profiles.jsonl")
    expected = []
    totals = {}
    for group, path, _ in groups(output):
        names = scope["studies"][group]["markers"]
        probes = probes_at(path)
        typed = read(path / "direct.json")
        result = reconcile(path, graph, typed, probes=probes)
        result.update(reference_version="yago-rectangles-v1")
        require(result == read(path / "manifest.json"), "invalid typed targets")
        proofs = list(map(json.loads, (path / "proof.jsonl").read_bytes().splitlines()))
        require(proofs == result["cases"], "invalid proof")
        old = index(path / "rectangles.jsonl") if path != output else {}
        sweeps = index(path / "sweep.jsonl") if group == "original" else {}
        rows = []
        for name in probes.keys():
            if name not in names:
                continue
            row = records[name]
            require(row["group"] == group and row["nt"] == graph["sha256"], "profile provenance")
            require(typed[name] == count(row["profile"]["answer"]), "answer changed")
            if old:
                require(all(old[name][k] == v for k, v in row["profile"].items()), "v2 replay mismatch")
            if sweeps:
                for arm, control in (("direct", "paired"), ("all", "all_interiors")):
                    require(row["sweep"][arm] == sweeps[name][control], "sweep changed")
            expected.append(name)
            rows.append(row)
        totals[group] = summarize(rows)
    require(expected == list(records), "incorrect coverage or order")
    return totals


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--save", action="store_true")
    args = parser.parse_args()
    data = report(args.output)
    path = args.output / "summary.json"
    if args.save:
        save(path, data)
    else:
        require(read(path) == data, "wrong summary")
