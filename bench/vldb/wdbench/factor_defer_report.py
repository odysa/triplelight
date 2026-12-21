"""Compare delayed positioning to matched direct and ordered controls at each source."""

import argparse
from collections import Counter
import json
from pathlib import Path

from factor_compressed_cases import POLICIES, WITH_DEFER, WITH_DIRECT
from factor_compressed_report import METRICS
from factor_race import REQUESTS
from factor_race_report import paired
from factor_scope import digest, require
from factor_source import COUNTERS, sign, values
from run import unique_object

HISTORY = Path(__file__).resolve().parents[2] / "results/optional-source/report.json"
SHA = "8e02e40f3510a0d8600acd19ec1ce9984b471f7ef24e3bff1c783816d8f0bc8d"


def prior(old, new, phase):
    """Check all 12 overlapping policies on the 14 earlier cases, including controls."""
    repeated = {k: Counter() for k in COUNTERS}
    require(set(new) - set(old) == {"one", "repeated_sparse"} and len(old) == 14)
    for name, case in old.items():
        current = new[name]
        require(current["eligible"] == case["eligible"] and current["reference"] == case["reference"])
        for key in COUNTERS:
            before = values(case[phase], WITH_DIRECT, key)
            after = values(current[phase], WITH_DEFER, key)
            repeated[key].update(sign(after[arm] - before[arm]) for arm in WITH_DIRECT)
    return repeated


def compare(rows, metric, policy):
    """Lower medians for each metric. The cheaper fixed arm can differ by metric."""
    costs = []
    for row in rows:
        numbers = values(row, WITH_DEFER, metric)
        samples = {mode: numbers[f"{mode}/{policy}"] for mode in ("direct", "joined", "follow", "defer")}
        costs.append(dict(samples, fixed=min(samples["direct"], samples["joined"])))
    status = {name: paired(costs, "defer", name) for name in ("direct", "joined", "fixed", "follow")}
    totals = {key: sum(row[key] for row in costs) for key in costs[0]}
    return dict(totals=totals, comparisons=status)


def summary(cases, phase):
    rows = [case[phase] for case in cases.values() if case["eligible"]]
    support = Counter()
    for sample in rows:
        support.update(sample["logical"]["delayed"])
    contrast = {metric: {policy: compare(rows, metric, policy) for policy in POLICIES}
                for metric in ("probes", *METRICS)}
    return dict(eligible=len(rows), suffix=support, contrast=contrast)


def reduce(path):
    original, current = HISTORY.read_bytes(), path.read_bytes()
    require(digest(original) == SHA)
    old, new = (json.loads(data, object_pairs_hook=unique_object) for data in (original, current))
    require(old["order"] == list(WITH_DIRECT) and new["order"] == list(WITH_DEFER))
    require(set(old["panels"]) == set(new["panels"]))
    panels = {}
    for size, panel in new["panels"].items():
        earlier = old["panels"][size]
        require(earlier["inputs"] == panel["inputs"])
        if panel.get("incomplete"):
            panels[size] = dict(incomplete=True)
            continue
        panels[size] = {phase: dict(summary(panel["cases"], phase),
                                    repeated=prior(earlier["cases"], panel["cases"], phase))
                        for phase in REQUESTS}
    return dict(previous=SHA, current=digest(current), panels=panels)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    with args.output.open("x") as out:
        json.dump(reduce(args.report), out, sort_keys=True, indent=2)
        out.write("\n")
