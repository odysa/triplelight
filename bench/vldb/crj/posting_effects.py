"""Check the actual GCP operations against the independent posting-cost solver."""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from bridge_effects import cases
from producer_effects import compare
from trials import require


COUNTERS = ("events", "edges", "items", "edge_items", "reused", "reused_edges", "rounds")


def samples(rows):
    data = {}
    for s in rows:
        require(len(s["batches"]) == 1 and s["status"] == "ok", "incomplete batch")
        b = s["batches"][0]
        require(b["strategy"] == s["arm"] and not b["fallback"], "inactive policy")
        data[s["id"]] = b
    return data


def reference(root, split):
    if split == "postings":
        return {}
    with (root / (split + ".jsonl")).open() as f:
        return {(x["id"], x["model"]): x for x in map(json.loads, f)}


def verify(group, model, rows, ref):
    keys = [model, "memo-" + model, "union-" + model]
    by_arm = {a: samples(rows[a]) for a in keys}
    sums = {}
    for arm, records in by_arm.items():
        for key, x in records.items():
            eager = by_arm[model][key]
            count = x["events"]
            require(x["eligible"] == eager["eligible"] and x["pairs"] == eager["pairs"], "shape drift")
            if arm == model:
                require(count == 2*x["rounds"] == x["seeks"], "unexpected eager events")
                continue
            kind = arm.split("-")[0]
            require(count == x["items"] + x["reused"] and x["seeks"] == x["items"]
                    and x["edges"] == x["edge_items"] + x["reused_edges"], "lost purchase or delivery")
            if kind == "memo":
                require(all(x[k] == eager[k] for k in ("events", "rounds", "edges")), "memo changed events")
            else:
                require(x["items"] == 2*x["rounds"], "unmatched purchase")
            if group == "postings":
                family, size = key.rsplit("-", 1)
                n = int(size)
                if family in ("shared-sinks", "shared-sources"):
                    expected = 4*n + 1 + n*(2*n+3) if kind == "memo" else 8*n+2
                    require(x["items"] == expected, "shared-hub separation changed")
                if family == "private-sinks":
                    require(x["reused"] == 0, "private control unexpectedly shares")
                continue
            pred = ref[key, model]
            require(pred["eligible"] == x["eligible"] and pred["bound"]["exact"], "wrong oracle scope")
            if x["eligible"]:
                require(all(x[k] == pred[kind][k] for k in COUNTERS), "worker disagrees with solver")
                if kind == "union":
                    require(x["items"] <= 2*pred["bound"]["lower"], "competitive bound failed")
            else:
                require(count == 0, "unexpected control work")
        sums[arm] = {k: sum(x.get(k, 0) for x in records.values())
                     for k in (*COUNTERS, "seeks", "scheduler_ns", "probe_ns")}
        sums[arm]["peak_bytes"] = max(x["peak_bytes"] for x in records.values())
    return sums


def report(root, work):
    summary = json.loads((root / "summary.json").read_bytes())
    require(all(list(arm["status"]) == ["ok"] for block in summary.values() for arm in block["arms"].values()),
            "missing observations")
    result = {}
    for split in ("tiny", "train", "held", "postings"):
        ref = reference(root.parent / "crj-posting-oracle", split)
        record = result[split] = {}
        for mode in ("ids", "http"):
            rows = cases(root, work, split, mode)
            ops = {}
            times = {}
            for model in ("paired", "meeting"):
                ops.update(verify(split, model, rows, ref))
                if split in ("held", "postings"):
                    values = summary[f"{split}-{mode}-timed"]["query_ms_or_status"]
                    memo, union = "memo-" + model, "union-" + model
                    for a, b in ((model, memo), (memo, union), (model, union), ("main", union)):
                        times[a + "/" + b] = compare(values, a, b)
            record[mode] = dict(work=ops, timing=times)
        for arm, entry in record["ids"]["work"].items():
            require(all(entry[k] == record["http"]["work"][arm][k] for k in COUNTERS), "interface drift")
    return result


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        print(json.dumps(report(Path(sys.argv[1]), Path(tmp)), indent=2))
