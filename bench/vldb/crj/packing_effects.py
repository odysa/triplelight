"""Compare six count kernels with checked rank widths and independent outputs."""
from collections import Counter
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from bridge_effects import cases
from producer_effects import compare
from trials import require

KERNELS = ("count", "packed", "grouped", "interval", "regular", "compressed")
PAIRS = (("count", "packed"), ("count", "grouped"), ("grouped", "interval"),
         ("grouped", "regular"), ("regular", "compressed"), ("interval", "compressed"),
         ("count", "compressed"))
FIELDS = ("scc_bytes", "support_bytes", "component_bytes", "support_seeks", "degree_probes",
          "interval_proofs", "regular_components", "sparse_targets", "multiplicity")


def evidence(rows):
    seen = {}
    for arm in KERNELS:
        records = {}
        strategy = "closed-count" if arm == "count" else f"closed-{arm}-count"
        for sample in rows[f"closed-{arm}"]:
            require(sample["status"] == "ok" and len(sample["closed_stats"]) == 1, "count failed")
            trace = sample["closed_stats"][0]
            require(trace["strategy"] == strategy and not trace["fallback"]
                    and trace["rows"] == 1 and trace["prefixes"] == 0, "wrong count plan")
            records[sample["id"]] = {k: v for k, v in trace.items() if k != "elapsed_ns"}
        seen[arm] = records
    for key, base in seen["count"].items():
        for arm in KERNELS:
            value = seen[arm][key]
            require(all(value[k] == base[k] for k in ("candidates", "domain_seeks", "scc_seeks",
                                                       "vertices", "multiplicity")), "count input or result drift")
            packed = 2 if value["candidates"] <= 65535 else 4
            require(value["rank_bytes"] == (packed if arm == "packed" else 8), "wrong width")
            require(value["scc_bytes"] * 8 == base["scc_bytes"] * value["rank_bytes"], "SCC allocation")
            if arm not in ("interval", "compressed"):
                require(not value.get("interval_proofs") and not value.get("degree_probes"), "interval leak")
            if arm not in ("regular", "compressed"):
                require(not value.get("regular_components"), "regularity leak")
    return seen


def report(root, work):
    summary = json.loads((root / "summary.json").read_bytes())
    result = {}
    for name in ("small", "dense", "sparse", "pressure"):
        trials = {}
        pair = []
        for mode in ("ids", "http"):
            rows = cases(root, work, name, mode)
            pair.append(evidence(rows))
            stats = summary[f"{name}-{mode}-timed"]
            require(all(list(stats["arms"]["closed-" + k]["status"]) == ["ok"] for k in KERNELS),
                    "missing kernel observation")
            trials[mode] = dict(
                diagnostic={a: dict(Counter(r["status"] for r in records)) for a, records in rows.items()},
                timed={a + "/" + b: compare(stats["query_ms_or_status"], "closed-" + a, "closed-" + b)
                       for a, b in PAIRS})
        require(pair[0] == pair[1], "different dispatch, work or count across interfaces")
        trials["totals"] = {a: {k: sum(x.get(k, 0) for x in rows.values()) for k in FIELDS}
                            for a, rows in pair[0].items()}
        result[name] = trials
    return result


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        print(json.dumps(report(Path(sys.argv[1]), Path(tmp)), indent=2))
