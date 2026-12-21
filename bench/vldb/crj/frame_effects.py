"""Reconcile paired frame campaigns, including refusals and unstable speedups."""
from collections import Counter, defaultdict
import json
from pathlib import Path
from statistics import geometric_mean, median
import sys
from tempfile import TemporaryDirectory

from check_trials import inspect, percentile
from frame_ledger import observations
from frame_metrics import FRAME, LANES, check_fixture
from open_effects import paired
from orbit_effects import measured
from replay_campaign import unpack
from trials import checksum, require

WORK = ("rows", "pairs", "events", "edges", "seeks", "rounds", *FRAME, *LANES)
ARMS = ("main", "disabled", "meeting", "frame-control", "frame-advance", "frame-range",
        "frame-direct", "frame-meeting", "frame-packed", "frame-carry")
CONTRASTS = [("frame-control", "frame-" + change) for change in
             ("advance", "range", "direct", "meeting", "packed", "carry")] + [
    ("meeting", "frame-control"), ("meeting", "frame-meeting"), ("main", "frame-meeting"),
    ("frame-advance", "frame-meeting"), ("frame-meeting", "frame-packed"),
    ("frame-meeting", "frame-carry"), ("frame-packed", "frame-carry")]


def counters(samples, fields):
    events = [b for row in samples if row["status"] == "ok" for b in row["batches"] if not b["fallback"]]
    return dict(completed=len(events),
                fallback=[r["id"] for r in samples if any(b["fallback"] for b in r["batches"])],
                failed={r["id"]: r["status"] for r in samples if r["status"] != "ok"},
                peak_bytes=max((b["peak_bytes"] for b in events), default=0),
                totals={k: sum(b.get(k, 0) for b in events) for k in fields if any(k in b for b in events)})


def tail(samples, mode):
    """Attribute the pooled completion p99 without using repeats as independent launches."""
    launches = {}
    for row in samples:
        if row["repeat"] >= 0:
            launches.setdefault((row["block"], row["worker"]), []).append(row)
    require([block for block, _ in launches] == [0, 0, 1, 1], "incomplete mirror")
    series = [[(r[mode + "_ns"], r) for r in launch if r["status"] == "ok"]
              for launch in launches.values()]
    all_times = [t for launch in series for t in launch]

    def p99(pools):
        times = [ns for pool in pools for ns, _ in pool]
        return percentile(times, 99) if times else None

    # Keep all observations tied at the nearest rank. Preserve every
    # attempt in the ledger, including failures outside the quantile.
    largest = sorted(all_times, key=lambda pair: -pair[0])
    if largest:
        cutoff = largest[len(largest) // 100][0]
        largest = [pair for pair in largest if pair[0] >= cutoff]
    return dict(workers=[w for _, w in launches],
                p99_by_rotation_ms=[p99(series[:2]), p99(series[2:])],
                p99_without_launch_ms=[p99(series[:j] + series[j + 1:]) for j in range(4)],
                at_or_above_p99=[dict(id=r["id"], repeat=r["repeat"], worker=r["worker"], ns=ns)
                                 for ns, r in largest])


def rotations(samples, common, mode, base, treatment):
    """Rotation medians and family deletion sensitivity use cases as units."""
    if not common:
        return {}
    times = {}
    for arm in (base, treatment):
        groups = defaultdict(list)
        for row in samples[arm]:
            if row["id"] in common and row["repeat"] >= 0:
                require(row["status"] == "ok", "unpaired timing")
                groups[row["block"], row["id"]].append(row[mode + "_ns"])
        require(len(groups) == 2 * len(common) and all(len(v) == 6 for v in groups.values()), "rotation drift")
        times[arm] = {k: median(v) for k, v in groups.items()}
    ratios = {k: [times[base][i, k] / times[treatment][i, k] for i in (0, 1)] for k in common}
    each = {k: median(times[base][i, k] for i in (0, 1)) /
               median(times[treatment][i, k] for i in (0, 1)) for k in common}
    families = sorted({k.rsplit("-", 1)[0] for k in common})
    return dict(rotation_gm=[round(geometric_mean(t[i] for t in ratios.values()), 6) for i in (0, 1)],
                wins_both=sum(min(v) > 1 for v in ratios.values()),
                losses_both=[k for k, t in ratios.items() if max(t) < 1],
                mixed=[k for k, t in ratios.items() if min(t) <= 1 <= max(t)],
                without_family={f: round(geometric_mean(v for k, v in each.items()
                                                        if k.rsplit("-", 1)[0] != f), 6)
                                for f in families if len(families) > 1})


def matched(root, work, panel, mode, phase, source):
    key = f"{panel}-{mode}-{phase}"
    folder = work / key
    unpack(root / key, folder)
    meta, rows = inspect(folder)
    require(meta["mode"] == mode and meta["diagnostics"] == (phase == "diagnostic")
            and meta["boot_sha256"] == source["boot_sha256"] and meta["threads"] == 4
            and meta["cache_mib"] == 512 and meta["timeout_s"] == 60
            and meta["memory_mib"] == (32 if panel.endswith("32") else 1), "changed controls")
    return meta, rows


def report(root, tmp, *, suites=("frames",), arms=ARMS, contrasts=CONTRASTS, fields=WORK):
    source = json.loads((root / "provenance.json").read_bytes())
    require(source["campaign_sha256"] == checksum(root / "campaign.json"), "campaign changed")
    spec = json.loads((root / "campaign.json").read_bytes())
    summary = json.loads((root / "summary.json").read_bytes())
    expected = {suite + str(cap) for suite in suites for cap in (1, 32)}
    require(expected == spec["fixtures"].keys(), "incomplete panel")
    result, counts = {}, Counter()
    for suite in suites:
        orders = {}
        for cap in (1, 32):
            name = suite + str(cap)
            phases = ["diagnostic", "timed"] if cap == 32 else ["diagnostic"]
            require(spec["fixtures"][name]["phases"] == phases, "missing phase")
            group = result[name] = {}
            recorded = None
            for mode in ("ids", "http"):
                output = group[mode] = {}
                for phase in phases:
                    meta, rows = matched(root, tmp, name, mode, phase, source)
                    require(tuple(rows) == arms and meta["binaries"] == spec["binaries"][mode],
                            "changed workers or policies")
                    counts.update(r["status"] for samples in rows.values() for r in samples)
                    if phase == "diagnostic":
                        check = check_fixture(meta, rows)
                        require(group.setdefault("audit", check) == check, "different validation counts")
                        details = observations(rows)
                        require(recorded is None or recorded == details, "different work across interfaces")
                        recorded = details
                        for (arm, query), (status, _, batches) in details.items():
                            for b in batches:
                                if "demand_sha256" in b and status == "ok" and not b["fallback"]:
                                    digest = b["demand_sha256"]
                                    require(orders.setdefault(query, digest) == digest, "different order or proof")
                        group["work"] = {k: counters(v, fields) for k, v in rows.items()}
                        output["timers"] = {k: counters(v, ("scheduler_ns", "probe_ns"))["totals"]
                                            for k, v in rows.items() if k not in ("main", "disabled")}
                    else:
                        values = summary[f"{name}-{mode}-timed"]["query_ms_or_status"]
                        output["measured"] = {k: measured(v, mode) for k, v in rows.items()}
                        output["tails"] = {k: tail(v, mode) for k, v in rows.items()}
                        comparisons = output["comparisons"] = {}
                        for a, b in contrasts:
                            data = paired(values, a, b)
                            common = data.pop("common")
                            comparisons[f"{a}/{b}"] = dict(common=len(common), **data,
                                                          **rotations(rows, common, mode, a, b))
    require(sum(counts.values()) == sum(v["attempts"] for v in summary.values()), "attempt drift")
    return dict(attempts=counts, groups=result)


if __name__ == "__main__":
    with TemporaryDirectory() as temp:
        print(json.dumps(report(Path(sys.argv[1]), Path(temp)), indent=2))
