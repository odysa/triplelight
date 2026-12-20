#!/usr/bin/env python3
"""Reconcile orbit work, resource failures, paired ratios and every measured sample."""
from collections import Counter, defaultdict
import json
from pathlib import Path
from statistics import geometric_mean, median
import sys
from tempfile import TemporaryDirectory

from bridge_effects import cases
from check_trials import inspect, percentile
from open_effects import observed, paired, timing
from replay_campaign import unpack
from trials import checksum, require


# The cumulative coverage walk and the reciprocal optimization are distinct.
# Comparing every mode to the final mode alone confounds both contributions.
CONTRASTS = (("compact", "chain"), ("chain", "cover"), ("cover", "recover"),
             ("compact", "reciprocal"))
ROOTS = ("chain_roots", "cover_roots", "partial_roots", "recovered_roots", "reciprocal_roots", "compact_roots")


def work(rows):
    return {name: {r["id"]: [{k: v for k, v in step.items() if k != "elapsed_ns"}
                             for step in r.get("open_stats", [])] for r in samples}
            for name, samples in rows.items()}


def counters(physical):
    result = {}
    for arm, items in physical.items():
        events = [e for stages in items.values() for e in stages if "orbit_bytes" in e]
        if not events:
            continue
        fields = (*ROOTS, "orbit_attempts", "orbit_probes", "orbit_extensions", "membership_seeks",
                  "logical_active_rows", "active_rows", "logical_pivot_values", "pivot_values",
                  "logical_residual_values", "residual_values")
        result[arm] = dict(attempted=len(events), refused=sum(e["fallback"] for e in events),
                           peak_orbit=max(e["orbit_bytes"] for e in events),
                           peak_buffers=max(e["orbit_bytes"] + e.get("pivot_bytes", 0) for e in events),
                           **{key: sum(e.get(key, 0) for e in events) for key in fields})
    return result


def measured(samples, mode):
    """All measured wall times enter throughput. Latency quantiles use completions."""
    measured = [r for r in samples if r["repeat"] >= 0]
    times = [r[mode + "_ns"] for r in measured if r["status"] == "ok"]
    elapsed = sum(r["wall_ns"] for r in measured)
    return dict(attempts=len(measured), completed=len(times), elapsed_ns=elapsed,
                serial_qps=round(len(times) * 10**9 / elapsed, 5),
                worker_high_water=max(r.get("hwm_bytes", 0) for r in samples),
                **{f"p{p}_ms": percentile(times, p) if times else None for p in (50, 95, 99)})


def blocks(samples, common, mode, baseline):
    """Show sensitivity to mirror rotation, without treating repetitions as new queries."""
    if not common:
        return {}
    values = {}
    for arm in (baseline, "open-orbit"):
        times = defaultdict(list)
        for r in samples[arm]:
            if r["id"] in common and r["repeat"] >= 0:
                require(r["status"] == "ok", "incomplete paired case")
                times[r["id"], r["block"]].append(r[mode + "_ns"])
        require(set(times) == {(key, i) for key in common for i in (0, 1)}
                and all(len(group) == 6 for group in times.values()), "incomplete rotation")
        values[arm] = {key: median(group) for key, group in times.items()}
    ratios = {k: [values[baseline][k, i] / values["open-orbit"][k, i]
                  for i in (0, 1)] for k in common}
    return dict(geomean=[round(geometric_mean(t[i] for t in ratios.values()), 6) for i in (0, 1)],
                wins=[k for k, t in ratios.items() if min(t) > 1],
                losses=[k for k, t in ratios.items() if max(t) < 1],
                mixed=[k for k, t in ratios.items() if min(t) <= 1 <= max(t)])


def sensitivity(values, common):
    """Influence of removing each entire family, including all directions and sizes."""
    result = {}
    for family in sorted({key.rsplit("-", 2)[0] for key in common}):
        ratios = [values["open-compact"][key] / values["open-orbit"][key]
                  for key in common if key.rsplit("-", 2)[0] != family]
        if ratios:
            result[family] = round(geometric_mean(ratios), 6)
    return result


def report(root, tmp):
    provenance = json.loads((root / "provenance.json").read_bytes())
    require(provenance["campaign_sha256"] == checksum(root / "campaign.json"), "changed campaign")
    fixture = json.loads((root / "campaign.json").read_bytes())["fixtures"]
    summary = json.loads((root / "summary.json").read_bytes())
    require(set(fixture) == {family + cap for family in ("default", "orbit", "pressure") for cap in ("1", "8")},
            "incomplete campaign")
    result, counts = {}, Counter()
    for name, spec in fixture.items():
        group = {}
        by_mode = [cases(root, tmp, name, mode) for mode in ("ids", "http")]
        observations = [observed(rows) for rows in by_mode]
        require(observations[0] == observations[1] and work(by_mode[0]) == work(by_mode[1]),
                "different work or dispatch across interfaces")
        group["work"] = counters(work(by_mode[0]))
        expected = ["diagnostic"] if name in ("default1", "orbit1") else ["diagnostic", "timed"]
        require(spec["phases"] == expected, "missing phase")
        for phase in expected:
            for mode in ("ids", "http"):
                key = f"{name}-{mode}-{phase}"
                panel = summary[key]
                meta = json.loads((root / key / "manifest.json").read_bytes())
                require(meta["boot_sha256"] == provenance["boot_sha256"], "different benchmark boot")
                for stats in panel["arms"].values():
                    counts.update(stats["status"])
                if phase != "timed":
                    continue
                unpack(root / key, tmp / key)
                manifest, samples = inspect(tmp / key)
                require(manifest["mode"] == mode, "wrong timing mode")
                comparisons = timing(panel, observations[0], "open-orbit")
                common = comparisons["open-compact"]["common"]
                group[mode] = dict(
                    measured={k: measured(rows, mode) for k, rows in samples.items()},
                    compact_rotations=blocks(samples, common, mode, "open-compact"),
                    recovery_rotations=blocks(samples, comparisons["open-recover"]["common"], mode, "open-recover"),
                    compact_excluding_family=sensitivity(panel["query_ms_or_status"], common),
                    vs_orbit=comparisons,
                    ablations={a + "/" + b: paired(panel["query_ms_or_status"], "open-" + a, "open-" + b)
                               for a, b in CONTRASTS})
        result[name] = group
    require(sum(counts.values()) == sum(v["attempts"] for v in summary.values()), "attempt drift")
    return dict(attempts=counts, groups=result)


if __name__ == "__main__":
    with TemporaryDirectory() as temp:
        print(json.dumps(report(Path(sys.argv[1]), Path(temp)), indent=2))
