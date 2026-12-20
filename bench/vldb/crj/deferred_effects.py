"""Check the one-event ledger against both controls and retain every latency loss."""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from bridge_effects import cases
from producer_effects import compare
from trials import require

EAGER = {"defer-" + arm: ("paired" if arm == "direct" else "meeting")
         for arm in ("forward", "reverse", "reuse", "degree", "direct")}
SHAPE = ("eligible", "reason", "rows", "sources", "targets", "pairs", "plus", "inverse",
         "predicate_known", "rounds")
WORK = ("events", "edges", "seeks", "rounds", "counts", "deferred", "repaid")


def dispatch(samples, extra=()):
    result = {}
    for row in samples:
        require(row["status"] == "ok" and len(row["batches"]) == 1, "incomplete batch")
        batch = row["batches"][0]
        require(batch["strategy"] == row["arm"] and not batch["fallback"], "wrong arm or fallback")
        result[row["id"]] = {k: batch[k] for k in set(SHAPE + WORK + extra) if k in batch}
    return result


def check(rows):
    by_arm = {a: dispatch(rows[a]) for a in (*EAGER, "paired", "meeting")}
    for arm, base in EAGER.items():
        for key, b in by_arm[arm].items():
            c = by_arm[base][key]
            require(all(b[k] == c[k] for k in SHAPE), "changed demand or virtual work")
            require(b["deferred"] >= b["repaid"] >= 0, "negative debt")
            owed = b["deferred"] - b["repaid"]
            require(owed <= min(b["rounds"], max(0, b["sources"] + b["targets"] - 1)), "excess debt")
            require(b["events"] + owed == c["events"] == 2 * c["rounds"], "coupling failure")
            require(b["seeks"] <= c["seeks"] and b["edges"] <= c["edges"], "added physical work")
            if arm != "defer-degree":
                require(b["counts"] == c["counts"], "unexpected degree probe")
    return by_arm


def report(root, work):
    summary = json.loads((root / "summary.json").read_bytes())
    require(all(list(v["status"]) == ["ok"] for s in summary.values() for v in s["arms"].values()),
            "recheck completions before timing comparisons")
    result = {}
    for name in ("tiny", "train", "held"):
        ids, http = [check(cases(root, work, name, mode)) for mode in ("ids", "http")]
        require(ids == http, "different interface work")
        totals = {a: {k: sum(x.get(k, 0) for x in records.values()) for k in WORK}
                  for a, records in ids.items()}
        result[name] = {"totals": totals}
        if name == "held":
            for mode in ("ids", "http"):
                values = summary[f"{name}-{mode}-timed"]["query_ms_or_status"]
                result[name][mode] = {a: compare(values, base, a) for a, base in EAGER.items()}
    return result


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        print(json.dumps(report(Path(sys.argv[1]), Path(tmp)), indent=2))
