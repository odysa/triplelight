"""Reconcile the selected and executed open path operators, including failed dispatches."""
from collections import Counter
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from bridge_effects import cases
from producer_effects import compare
from trials import require


def observed(rows):
    results = {}
    for arm, records in rows.items():
        readings = {}
        for r in records:
            require(r["status"] in ("ok", "memory_limit"), "unclassified outcome")
            steps = r.get("open_stats", [])
            require(bool(steps) == arm.startswith("open-"), "missing diagnostic or active control")
            deliveries = [e for e in steps if not e.get("fallback") and e["strategy"] != "open-lower"]
            require(len(deliveries) <= 1 and (not deliveries or r["status"] == "ok"), "spurious completion")
            readings[r["id"]] = dict(status=r["status"], route=[
                e["strategy"] + ("-refused" if e.get("fallback") else "") for e in steps],
                pivot_declined=any(e.get("pivot_declined", False) for e in steps))
        results[arm] = readings
    return results


def paired(values, baseline, treatment):
    a, b = values[baseline], values[treatment]
    common = [k for k in a if not isinstance(a[k], dict) and not isinstance(b[k], dict)]
    data = {name: {k: values[name][k] for k in common} for name in (baseline, treatment)}
    return dict(common=common,
                gained=[k for k in a if isinstance(a[k], dict) and not isinstance(b[k], dict)],
                lost=[k for k in a if not isinstance(a[k], dict) and isinstance(b[k], dict)],
                paired=compare(data, baseline, treatment) if common else None)


def timing(summary, routes, treatment="open-compact"):
    values = summary["query_ms_or_status"]
    require(values.keys() == routes.keys() and treatment in values, "missing timing arm")
    for arm, times in values.items():
        require(set(times) == set(routes[arm]), "missing cases")
        for key, v in times.items():
            status = routes[arm][key]["status"]
            require((type(v) in (int, float) and v > 0 and status == "ok") or
                    (isinstance(v, dict) and v == {status: 16}), "timing and diagnostic disagree")
    return {arm: paired(values, arm, treatment) for arm in values if arm != treatment}


def report(root, tmp):
    summary = json.loads((root / "summary.json").read_bytes())
    counts = Counter()
    for panel in summary.values():
        for arm in panel["arms"].values():
            counts.update(arm["status"])
    require(sum(counts.values()) == sum(p["attempts"] for p in summary.values()), "incomplete attempt ledger")
    result = dict(attempts=dict(counts), panels={})
    for name in ("default1", "default8", "pressure1", "pressure8"):
        group = {}
        for mode in ("ids", "http"):
            routes = observed(cases(root, tmp, name, mode))
            if "routes" in group:
                require(group["routes"] == routes, "worker dispatch discrepancy")
            group["routes"] = routes
            if name != "default1":
                group[mode] = timing(summary[f"{name}-{mode}-timed"], routes)
        result["panels"][name] = group
    return result


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        print(json.dumps(report(Path(sys.argv[1]), Path(tmp)), indent=2))
