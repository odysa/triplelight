"""Reconcile bridge and count dispatch, including failures outside the common set."""
from collections import Counter
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from check_trials import inspect
from producer_effects import compare
from replay_campaign import unpack
from trials import require


def cases(root, work, name, mode):
    key = f"{name}-{mode}-diagnostic"
    folder = work / key
    unpack(root / key, folder)
    manifest, rows = inspect(folder)
    require(all(list(manifest["query_sha256"]) == [r["id"] for r in records] for records in rows.values()),
            "wrong cases or repeats")
    return rows


def bridge(rows):
    by_arm = {}
    for arm in ("bridge-scalar", "bridge-bits", "extended"):
        require(all(len(sample["bridge_stats"]) == 1 for sample in rows[arm]), "wrong number of emissions")
        by_arm[arm] = [sample["bridge_stats"][0] for sample in rows[arm]]
    require(by_arm["extended"] == by_arm["bridge-bits"], "integrated work changed")
    fields = ("edges", "lists", "probes")
    for a, b in zip(by_arm["bridge-scalar"], by_arm["bridge-bits"]):
        require(a["complete"] and b["complete"] and (a["width"], b["width"]) == (1, 64), "inactive bridge")
        require(a["seeds"] == b["seeds"] and a["output"] == b["output"], "wrong witness count")
        require(all(a[k] >= b[k] for k in fields), "excess batched work")
    return {arm: {k: sum(v[k] for v in records) for k in (*fields, "output")} for arm, records in by_arm.items()}


def counts(rows):
    result = {}
    for sample in rows["closed-count"]:
        require(len(sample["closed_stats"]) == 1 and sample["status"] == "ok", "missing count")
        record = sample["closed_stats"][0]
        require(not record["fallback"] and record["strategy"] == "closed-count"
                and record["rows"] == 1 and record["prefixes"] == 0, "materialized a count")
        result[sample["id"]] = record["multiplicity"]
    return result


def report(root, tmp):
    summary = json.loads((root / "summary.json").read_bytes())
    result = {}
    for name, check in (("bridges", bridge), ("counts", counts), ("pressure", counts)):
        work = {}
        for mode in ("ids", "http"):
            rows = cases(root, tmp, name, mode)
            verified = check(rows)
            require(work.setdefault("diagnostic", verified) == verified, "interface-dependent operation")
            stats = summary[f"{name}-{mode}-timed"]
            if name == "pressure":
                work[mode] = {arm: dict(Counter(r["status"] for r in rs)) for arm, rs in rows.items()}
                require(not stats["common"], "check pressure cohort before comparing timings")
                continue
            require(all(list(a["status"]) == ["ok"] for a in stats["arms"].values()), "incomplete timing")
            if name == "bridges":
                pairs = [("main", "meeting"), ("meeting", "bridge-scalar"), ("bridge-scalar", "bridge-bits"),
                         ("main", "bridge-bits"), ("integrated", "extended")]
            else:
                pairs = [("main", "closed-components"), ("closed-components", "closed-count"),
                         ("main", "closed-count")]
            work[mode] = {a + "/" + b: compare(stats["query_ms_or_status"], a, b) for a, b in pairs}
        result[name] = work
    return result


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        print(json.dumps(report(Path(sys.argv[1]), Path(tmp)), indent=2))
