"""Replay source retention controls and count both beneficial and harmful paired effects."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import re

from clip_release import check, processing
from overlap_graph import Layout
from role_checks import records, require
from role_release import digest, read
from source_collect import SEAL
from source_ledger import audit
from source_plan import BLOCKS, PRIOR, fixed


PAIRS = (("spare", "off"), ("commit", "off"), ("commit", "spare"))


def contrast(values):
    """Positive differences are regressions in cost. Keep ties and both extremes."""
    data = sorted(values)
    return dict(n=len(data), total=sum(data), lower=sum(x < 0 for x in data),
                equal=data.count(0), higher=sum(x > 0 for x in data),
                minimum=data[0], maximum=data[-1], median=data[(len(data)-1)//2],
                p95=data[(95*len(data)+99)//100-1])


def paired(observations):
    deltas = defaultdict(list)
    for (group, _), options in observations.items():
        for left, right in PAIRS:
            if left in options and right in options:
                deltas[f"{group}-{left}-{right}"].append(options[left]-options[right])
    return {key: contrast(values) for key, values in deltas.items()}


def processing_changes(jobs, forecasts, items):
    """Classify samples using only registered first-pass and repeat predictions."""
    phases = {}
    for job, predictions in zip(jobs, forecasts):
        _, budget, panel, arm, i = job
        if arm != "spare":
            continue
        for j, row in enumerate(predictions):
            proof = row["proof"]
            phases[budget, panel, i, j] = proof.get("owners", proof.get("cache", {})).get("state", "bypass")
    cpu, calls, total = defaultdict(dict), defaultdict(dict), defaultdict(dict)
    for item in items:
        if item["status"] != "ok":
            continue
        stage, budget, panel, arm, block = item["job"]
        group = f"{budget}-{panel}-{stage}"
        cpu[group, block][arm] = item["user_us"] + item["system_us"]
        rows = records(item["samples"])["sample"]
        total[group, block][arm] = sum(x["ns"] for x in rows)
        for k, row in enumerate(rows):
            case, phase = divmod(k, 1 if stage == "first" else 4)
            role = phases[budget, panel, (case + block) % BLOCKS, phase]
            calls[group+"-"+role, (block, k)][arm] = row["ns"]
    return dict(child_cpu_us=paired(cpu), call_ns=paired(calls), summed_ns=paired(total))


def sequence_changes(rows):
    measures = defaultdict(dict)
    for (budget, panel, arm, i, j), _ in rows.items():
        if j:
            continue
        calls = [rows[budget, panel, arm, i, k] for k in range(4)]
        for metric in ("bytes", "reads", "paid", "high", "probes", "seeks", "visits"):
            group = f"{budget}-{panel}-{metric}"
            measures[group, i][arm] = sum(r[metric] for r in calls)
    return paired(measures)


def replay(folder):
    plan, forecasts = fixed()
    require(digest(plan) == SEAL and digest(forecasts) == plan["forecast"], "registration drift")
    physical = read(folder / "physical.json.gz")
    timed = read(folder / "processing.json.gz")
    for field in ("registration", "setup", "complete"):
        require(physical[field] == timed[field], "mismatched archives")
    require(plan == physical["registration"], "changed registration")
    prior = read(PRIOR)
    snapshot = physical["setup"]["snapshot"]
    require(snapshot == prior["setup"]["snapshot"], "changed graph, loader or physical layout")
    worker = physical["setup"]["worker"]
    require(re.fullmatch("[0-9a-f]{40}", worker["revision"]) and
            re.fullmatch("[0-9a-f]{64}", worker["sha256"]), "invalid worker stamp")
    captures = physical["samples"]
    jobs = timed["samples"]
    all_jobs = captures + jobs
    require(len(captures) == len(forecasts), "wrong number of diagnostics")
    require([item["job"] for item in all_jobs] == plan["jobs"], "omitted or reordered job")
    outcomes = Counter(x["status"] for x in all_jobs)
    require(physical["complete"] == dict(outcomes=outcomes, schedule=digest(plan["jobs"])), "completion")
    failures = [[x["job"], x["status"]] for x in all_jobs if x["status"] != "ok"]
    answers = {tuple(q["names"]): q for q in plan["oracle"]}

    def verify(item):
        return check(item, plan["cases"], answers)

    rows, work = audit(captures, forecasts, plan["cases"], Layout(snapshot), verify, prior["samples"])
    return dict(failures=failures, physical=work, sequence_cost=sequence_changes(rows),
                processing=processing(jobs, rows, verify),
                paired=processing_changes(plan["jobs"], forecasts, jobs))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    print(json.dumps(replay(args.folder), indent=2, sort_keys=True))
