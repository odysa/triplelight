"""Check every crossed/repeated answer, separate physical work from timed child accounting."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import re

from clip_collect import REGISTER
from clip_physical import PRIOR, evaluate
from clip_plan import fixed, pairs
from overlap_graph import Layout
from role_checks import records, require
from role_release import digest, read


def check(item, cases, oracle):
    stage = item["job"][0]
    events = records(item["samples"])
    require(set(events) == {"sample"}, "incomplete reply")
    phases = "a" if stage == "first" else "abab"
    seq = pairs(cases, item["job"])
    require(len(events["sample"]) == len(seq) * len(phases), "wrong sample count")
    for offset, reply in enumerate(events["sample"]):
        i, j = divmod(offset, len(phases))
        query = oracle[tuple(seq[i][phases[j]])]
        require(reply["repeat"] == j and (reply["count"], reply["digest"]) ==
                (query["count"], query["digest"]), f"answer mismatch {item['job']} {offset}")
        require(reply["packed"] in (0, 1) and all(type(v) is int and v >= 0
                for k, v in reply.items() if k != "digest"), "wrong worker counters")
    return events["sample"]


def summary(values):
    """Positive sample times in integer units. Nearest-rank percentiles."""
    data = sorted(values)
    require(data and all(type(x) is int and x >= 0 for x in data), "empty or negative timings")
    quantiles = {"p" + str(p): data[(len(data)*p+99)//100-1] for p in (50, 95, 99)}
    return dict(n=len(data), total=sum(data), **quantiles)


def processing(items, diagnostic, verify):
    duration, cpu = defaultdict(list), defaultdict(list)
    errors = []
    count = matched = 0
    for item in items:
        if item["status"] != "ok":
            continue
        require(not item["events"], "instrumentation during processing")
        stage, cache, panel, arm, block = item["job"]
        width = 1 if stage == "first" else 4
        key = f"{cache}-{panel}-{arm}-{stage}"
        require(min(item["user_us"], item["system_us"]) >= 0, "invalid CPU accounting")
        cpu[key].append(item["user_us"] + item["system_us"])
        for k, reply in enumerate(verify(item)):
            row, phase = divmod(k, width)
            count += 1
            require(set(reply) == {"ns", "count", "digest", "seeks", "probes", "packed", "repeat"}
                    and reply["ns"] > 0, "invalid timed sample")
            duration[f"{key}-{phase}"].append(reply["ns"])
            reference = diagnostic.get((cache, panel, arm, (row + block) % 24, phase))
            if reference is not None:
                matched += 1
                for field in ("packed", "seeks", "probes"):
                    if reference[field] != reply[field]:
                        errors.append([item["job"], k, field, reference[field], reply[field]])
    return dict(samples=count, paired=matched, route_errors=errors,
                child_cpu_us={k: summary(v) for k, v in cpu.items()},
                call_ns={k: summary(v) for k, v in duration.items()})


def replay(root):
    plan, forecasts = fixed()
    require(digest(plan) == REGISTER and digest(forecasts) == plan["forecast"], "registration drift")
    data = read(root / "physical.json.gz")
    timing = read(root / "processing.json.gz")
    for field in ("registration", "setup", "complete"):
        require(data[field] == timing[field], "conflicting archive " + field)
    require(plan == data["registration"], "wrong plan")
    snapshot = data["setup"]["snapshot"]
    require(snapshot == read(PRIOR)["setup"]["snapshot"], "graph or loader drift")
    Layout(snapshot)
    worker = data["setup"]["worker"]
    require(re.fullmatch("[0-9a-f]{40}", worker["revision"]) and
            re.fullmatch("[0-9a-f]{64}", worker["sha256"]), "worker stamp")
    items = data["samples"] + timing["samples"]
    require([r["job"] for r in items] == plan["jobs"], "missing or reordered job")
    outcomes = Counter(r["status"] for r in items)
    require(data["complete"] == dict(outcomes=outcomes, schedule=digest(plan["jobs"])), "completion drift")
    failures = [[r["job"], r["status"]] for r in items if r["status"] != "ok"]
    oracle = {tuple(q["names"]): q for q in plan["oracle"]}

    def verify(item):
        return check(item, plan["cases"], oracle)

    rows, physical = evaluate(data["samples"], forecasts, verify)
    return dict(failures=failures, physical=physical,
                processing=processing(timing["samples"], rows, verify))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    args = parser.parse_args()
    print(json.dumps(replay(args.folder), sort_keys=True, indent=2))
