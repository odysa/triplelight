"""Check paid rounds, closed frontiers and the joint read/delivery cost on both interfaces."""
import json
from math import isqrt
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from bridge_effects import cases
from posting_effects import COUNTERS, samples
from producer_effects import compare
from trials import require

WORK = (*COUNTERS, "seeks", "sealed", "dual", "funded")
TIMES = ("scheduler_ns", "probe_ns")


def exact(folder, split):
    if split not in ("tails", "tradeoff"):
        return {}
    with (folder / "mixed" / (split + ".jsonl")).open() as f:
        reference = {(r["id"], r["model"]): r for r in map(json.loads, f)}
    with (folder / "balanced" / (split + ".jsonl")).open() as f:
        checked = set()
        for row in map(json.loads, f):
            key = row["id"], row["model"]
            require(key in reference and key not in checked, "duplicate or unexpected balanced oracle")
            checked.add(key)
            reference[key]["balanced"] = row["union"]
    require(checked == set(reference), "incomplete balanced oracle")
    return reference


def verify(case, policy, x, base, control, reference):
    shape = ("eligible", "pairs", "sources", "targets", "plus", "inverse", "rows")
    require(all(x[k] == base[k] for k in shape), "change in demand")
    events, items = x["events"], x["items"]
    require(items == x["seeks"] and items + x["reused"] == events
            and x["edge_items"] + x["reused_edges"] == x["edges"], "posting accounting")
    if not x["eligible"]:
        require(events == 0, "a control did work")
        return
    model = policy.rsplit("-", 1)[-1]
    certified = reference[case, model] if reference else None
    if policy.startswith("balanced-"):
        maximum = max(x["sources"], x["targets"])
        phase = x["alpha_max"]
        require(x["alpha"] == 0 and 0 <= phase <= (1+isqrt(maximum-1) if maximum else 0),
                "invalid adaptive phase")
        require(x["rounds"] <= events <= 2*x["rounds"] and items <= x["funded"]
                and x["funded"] + events <= 2*x["dual"], "unfunded adaptive round")
        if certified:
            expected = certified["balanced"]
            require(all(x[k] == expected[k] for k in (*COUNTERS, "alpha_max", "dual", "funded")),
                    "adaptive policy differs from independent replay")
            require(items <= 4*phase*certified["posting_opt"], "posting bound exceeded")
    elif policy.startswith("weighted"):
        alpha = int(policy.split("-")[0][len("weighted"):])
        require(x["alpha"] == alpha and items <= x["funded"]
                and alpha*x["funded"] + events <= 2*x["dual"], "unfunded work")
        require(x["rounds"] <= events <= 2*x["rounds"], "no progress")
        if certified:
            expected = certified["weighted"][str(alpha)]
            require(all(x[k] == expected[k] for k in (*COUNTERS, "dual", "funded")), "price replay")
            require(x["dual"] <= expected["opt"] <= alpha*items + events, "invalid price sandwich")
    elif policy.startswith("memo-"):
        require(all(x[k] == base[k] for k in ("events", "edges", "rounds")), "changed eager work")
        if certified:
            require(all(x[k] == certified["memo"][k] for k in COUNTERS), "memo replay")
    else:
        require(items == 2*x["rounds"], "incomplete purchase")
        if policy.startswith("seal-"):
            require(all(x[k] == control[k] for k in ("items", "edge_items", "rounds", "seeks")),
                    "closed frontier changed purchases")
            require(0 <= x["sealed"] <= x["pairs"], "too many closed proofs")
        elif certified:
            require(all(x[k] == certified["union"][k] for k in COUNTERS), "union replay")
            require(items <= 2*certified["posting_opt"], "distinct bound")


def analyze(rows, reference, values):
    observed = {arm: samples(records) for arm, records in rows.items() if arm != "main"}
    work, timing = {}, {}
    for arm, records in observed.items():
        model = arm.rsplit("-", 1)[-1]
        if arm != model:
            for key, x in records.items():
                policy = arm
                if arm.startswith("arena-"):
                    policy = ("seal-" if arm.startswith("arena-seal-") else "union-") + model
                    expect = observed[policy][key]
                    require(all(x.get(k) == expect.get(k) for k in WORK), "ordinals changed logical work")
                verify(key, policy, x, observed[model][key], observed["union-" + model][key], reference)
        else:
            require(all(x["events"] == x["seeks"] == 2*x["rounds"] for x in records.values()), "eager drift")
        work[arm] = {k: sum(x.get(k, 0) for x in records.values()) for k in (*WORK, *TIMES)}
        work[arm]["peak_bytes"] = max(x["peak_bytes"] for x in records.values())
        if values:
            for base in ("main", model, "union-" + model):
                if base != arm:
                    timing[base + "/" + arm] = compare(values, base, arm)
            if arm.startswith(("arena-seal-", "balanced-")):
                seal = "seal-" + model
                timing[seal + "/" + arm] = compare(values, seal, arm)
    return dict(work=work, timing=timing)


def report(root, work):
    summary = json.loads((root / "summary.json").read_bytes())
    require(all(set(arm["status"]) == {"ok"} for panel in summary.values() for arm in panel["arms"].values()),
            "incomplete campaign")
    specs = json.loads((root / "campaign.json").read_bytes())["fixtures"]
    result = {}
    for split, spec in specs.items():
        reference = exact(root.parent / "crj-posting-oracle", split)
        modes = result[split] = {}
        for mode in ("ids", "http"):
            rows = cases(root, work, split, mode)
            require(set(spec["arms"]) == set(rows), "missing policy")
            values = summary.get(f"{split}-{mode}-timed", {}).get("query_ms_or_status")
            modes[mode] = analyze(rows, reference, values)
        for arm, data in modes["ids"]["work"].items():
            require(all(data[k] == modes["http"]["work"][arm][k] for k in WORK), "interface drift")
    return result


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        print(json.dumps(report(Path(sys.argv[1]), Path(tmp)), indent=2))
