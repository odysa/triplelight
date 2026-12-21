#!/usr/bin/env python3
"""Replay immutable layout panels, including the interrupted first attempt."""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from math import fsum
from pathlib import Path
from statistics import median

from layout_oracle import expected
from layout_report import report, samples
from layout_trials import EXECUTABLES, FILES, require


DATA = Path(__file__).resolve().parents[1] / "results"
SUITES = ("watdiv", "bsbm", "lubm")
TIMERS = ("ids_cold", "ids_warm", "http_cold", "http_warm")
# Earlier experimental drivers recorded opening formats in the
# post-timing checks and had no TL_FAST_V5 flag. Only these checked
# captures can use that schema. Fresh trials require the current one.
CAPTURES = {
    "shared-layout-v2": ("2d92be657740998c306d45bde188a536a72d84de42481f81f026746ef9c1d4f1", True),
    "shared-layout-v3": ("ad9c2bfe44aa4e89820724c5907093e1abafc3f6dbb21ab3642ae6ac39a248ef", True),
    "shared-layout-v4": ("414bc0c1753260f238faf800766bd25b5b595fc1072d3573ef1b8ec45b807ac3", True),
    "shared-layout-v5": ("aea3fa48ddbc0f846ebd952210a38f79a5c71601be4abfe4083090cb02849d6a", False),
}


# Each pair has a fixed direction. Several compare releases, so the
# program identity is explicit in addition to the arm labels.
CONTRASTS = {
    "shared-layout-v3": (
        ("adaptive", "direct"), ("direct", "direct_coalesced"),
        ("direct_coalesced", "cap500"), ("direct_coalesced", "cap1000"), ("cap1000", "cap500"),
    ),
    "shared-layout-v4": (
        ("cap1000", "cap500"), ("profile1000", "profile500"),
        ("cap500", "profile500"), ("cap1000", "profile1000"),
    ),
    "shared-layout-v5": (
        ("main", "packing_control"), ("packing_control", "packing"),
        ("packing_control", "gap"), ("packing_control", "dictionary"),
        ("packing_control", "adaptive"), ("packing", "gap"), ("packing", "dictionary"),
        ("packing", "adaptive"), ("gap", "adaptive"), ("dictionary", "adaptive"),
        ("adaptive", "combined"),
    ),
}


def load(path):
    return json.loads(path.read_bytes())


def check_bytes(data, key):
    require(sha256(data).hexdigest() == key, "evidence digest mismatch")


def inventory(root, digest):
    """Check every file against the checksums from the collecting host."""
    check_bytes((root / "capture.json").read_bytes(), digest)
    capture = load(root / "capture.json")
    manifest = (root / "CHECKSUMS").read_bytes()
    check_bytes(manifest, capture["checksums_sha256"])
    names = {f"{s}/{name}" for s in SUITES for name in
             ("complete.json", "setup.json", "frames.json", "samples.jsonl")} | {"boot", "bins"}
    for line in manifest.decode().splitlines():
        key, name = line.split()
        require(name in names, "unexpected inventory entry")
        names.remove(name)
        path = root / name
        check_bytes(samples(path.parent) if path.name == "samples.jsonl" else path.read_bytes(), key)
    require(not names, "missing inventory entry")
    return capture


def check_programs(meta, programs, bins):
    used = {}
    for arm, (role, _, _) in meta["policies"].items():
        tag = programs[role]["tag"]
        for exe in EXECUTABLES:
            key = f"../{tag}/{exe}"
            require(used.setdefault(key, meta["releases"][arm][exe]) == meta["releases"][arm][exe],
                    "different executable for the same worker")
    require(sorted((digest, key) for key, digest in used.items()) == sorted(bins), "worker drift")


def physical(files):
    return {k: (v["sha256"], v["bytes"]) for k, v in files.items()}


def check_partial(root, capture):
    """The failed pass has no complete seal and contributes no timings."""
    path = root / "partial"
    partial = capture["partial"]
    raw = samples(path)
    check_bytes(raw, partial["files"]["samples.jsonl"])
    check_bytes((path / "setup.json").read_bytes(), partial["files"]["setup.json"])
    again = root / "watdiv"
    setup = load(path / "setup.json")
    control = load(again / "setup.json")
    require(setup.pop("timestamp") < control.pop("timestamp") and setup == control, "restart protocol changed")
    records = list(map(json.loads, raw.splitlines()))
    restart = iter(map(json.loads, samples(again).splitlines()))
    require(len(records) == 12 and [r["arm"] for r in records[-2:]] == ["unbuffered", "buffered"],
            "wrong first pass boundary")
    for row in records:
        rerun = next(restart)
        require(row["kind"] == "build" and row["arm"] == rerun["arm"] and row["block"] == rerun["block"]
                and physical(row["files"]) == physical(rerun["files"]), "restart changed store")
    first, second = (physical(row["files"]) for row in records[-2:])
    changed = [k for k in FILES if first[k] != second[k]]
    require(changed == ["MANIFEST", "pos"] and all(first[k][1] == second[k][1] for k in changed),
            "expected the physical-order discrepancy")
    return {"builds": len(records), "changed_files": changed, "stopped_at": partial["last_error"]}


def check_frames(path, rows):
    """The same file digest must always refer to the same directory."""
    files = {r["arm"]: r["files"] for r in rows if r["kind"] == "build"}
    identities = {}
    count = 0
    for arm, orders in load(path / "frames.json").items():
        for item in orders:
            count += item["checked_rows"]
            for name, identity in zip(("main", arm), item["identities"], strict=True):
                key = files[name][item["order"]]["sha256"]
                require(len(bytes.fromhex(identity)) == 32 and identities.setdefault(key, identity) == identity,
                        "inconsistent directory identity")
    return count


def answer_counts(summary, keys, oracle):
    """Count only complete responses for which the canonical bag is known."""
    require(set(summary["common"]) == set(keys) and not summary["excluded"], "incomplete cohort")
    require(summary["typed"] == {k: oracle[k] for k in keys}, "disagreement with generated graph")
    total = Counter()
    for timer in TIMERS:
        for arm in summary[timer].values():
            n = arm["attempts"]
            require(arm["outcomes"] == {"ok": n} and n % len(keys) == 0, "incomplete responses")
            total["answers"] += n
            total["rows"] += (n // len(keys)) * sum(oracle[k][0] for k in keys)
    return total


def occurrences(records):
    """Do not pool five repeats from one process with a second launch."""
    by_arm = defaultdict(list)
    times = defaultdict(lambda: defaultdict(list))
    visits = Counter()
    for row in records:
        arm = row["arm"]
        if row["kind"] == "build":
            by_arm[arm].append(row["wall_s"])
        else:
            query, mode = row["query"], row["mode"]
            if not row["repeat"]:
                visits[arm, query, mode] += 1
            pos = visits[arm, query, mode] - 1
            timer = mode + ("_warm" if row["repeat"] else "_cold")
            times[arm, timer, pos][query].append(row[mode + "_ns"])
    require(set(visits.values()) == {2}, "requires two mirrored query launches")
    totals = {arm: dict(build_s=values, **{
        timer + "_ms": [fsum(median(ns) for ns in times[arm, timer, pos].values()) / 1e6
                        for pos in range(2)] for timer in TIMERS})
            for arm, values in by_arm.items()}
    cases = {arm: {timer: {query: [median(times[arm, timer, pos][query]) for pos in range(2)]
                           for query in times[arm, timer, 0]} for timer in TIMERS}
             for arm in by_arm}
    return totals, cases


def controls(builds, quantities, reference="main"):
    """Keep all lower-is-better coordinates separate, including lost launches."""
    control = quantities[reference]
    results = {}
    for arm, values in quantities.items():
        metrics = {}
        for key, series in values.items():
            deltas = [round(a - b, 9) for a, b in zip(series, control[key], strict=True)]
            metrics[key] = {"paired_deltas": deltas,
                            "wins": sum(d < 0 for d in deltas), "losses": sum(d > 0 for d in deltas)}
        strict = builds[arm]["store_bytes"] < builds[reference]["store_bytes"] and all(
            v["wins"] == len(v["paired_deltas"]) for v in metrics.values())
        results[arm] = dict(metrics=metrics, improves_every_pair=strict)
    return results


def case_effects(before, after):
    """Only count a win or loss if both mirrored launches agree strictly."""
    require(before.keys() == after.keys(), "different paired queries")
    delta = {}
    for query, times in before.items():
        other = after[query]
        require(len(other) == len(times) == 2, "missing launch")
        delta[query] = [(a - b) / 1e6 for a, b in zip(other, times, strict=True)]
    wins = sum(max(v) < 0 for v in delta.values())
    losses = sum(min(v) > 0 for v in delta.values())
    return dict(wins=wins, losses=losses, mixed_or_tied=len(delta) - wins - losses, delta_ms=delta)


def contrasts(pairs, meta, summary, totals, cases):
    builds = summary["builds"]
    result = []
    for a, b in pairs:
        comparison = controls(builds, {a: totals[a], b: totals[b]}, a)[b]
        costs = {key: builds[b][key] - builds[a][key] for key in
                 ("store_bytes", "pos_bytes", "median_cpu_s", "peak_rss_bytes", "peak_temporary_bytes")}
        if "full_scan" in builds[a] and "full_scan" in builds[b]:
            left, right = builds[a]["full_scan"], builds[b]["full_scan"]
            costs["donor_calls"] = right["osp_calls"] - left["osp_calls"]
            costs["scan_bytes"] = costs["pos_bytes"] + right["osp_bytes"] - left["osp_bytes"]
            costs["storage_plus_scan"] = costs["pos_bytes"] + costs["scan_bytes"]
        result.append(dict(reference=a, candidate=b, same_binary=meta["releases"][a] == meta["releases"][b],
                           cost_deltas=costs, **comparison,
                           queries={t: case_effects(cases[a][t], cases[b][t]) for t in TIMERS}))
    return result


def lane_savings(records):
    """Decompose exact physical savings. Both lane policies compete with V5."""
    builds = {r["arm"]: r["files"] for r in records if r["kind"] == "build"}
    require(builds["main"] == builds["packing_control"] == builds["packing"], "V5 file drift")
    for name in FILES[:2]:
        require(len({files[name]["bytes"] for files in builds.values()}) == 1, "changed metadata size")
    rows = {}
    for name in FILES[2:]:
        size = {arm: files[name]["bytes"] for arm, files in builds.items()}
        total = size["packing"] - size["adaptive"]
        gap = size["packing"] - size["gap"]
        dictionary = size["packing"] - size["dictionary"]
        overlap = gap + dictionary - total
        require(0 <= overlap <= min(gap, dictionary), "inconsistent lane savings")
        delta = size["adaptive"] - size["combined"]
        require(name == "pos" or delta == 0, "unexpected projection savings")
        rows[name] = dict(v5_bytes=size["packing"], gap=gap, dictionary=dictionary,
                          adaptive=total, overlap=overlap, extra_shared=delta)
    return rows


def separate_caps(before, after):
    """Compare disjoint launch ranges with the larger same-store spread, in nanoseconds."""
    require(len(before) == len(after) == 4, "need four launches for each call limit")
    spread = max(max(group) - min(group) for group in (before, after))
    faster = min(before) - max(after)
    slower = min(after) - max(before)
    result = "faster" if faster > spread else "slower" if slower > spread else "unresolved"
    return dict(before_ns=before, after_ns=after, spread_ns=spread,
                separation_ns=max(0, faster, slower), result=result)


def cap_replicates(cases, totals, meta):
    """Only the first build pass differs. Require identical files (checked in report), readers and settings."""
    arms = ("cap1000", "profile1000", "cap500", "profile500")
    for arm in arms:
        require(meta["releases"][arm] == meta["releases"]["cap1000"]
                and meta["settings"][arm]["query"] == meta["settings"]["cap1000"]["query"],
                "different query workers")
    rows = {}
    for timer in TIMERS:
        def compare_runs(get):
            baseline, measured, tight, other = [get(a) for a in arms]
            return separate_caps(baseline + measured, tight + other)
        cases_by_key = {query: compare_runs(lambda a: cases[a][timer][query])
                        for query in cases["cap1000"][timer]}
        totals_ns = {arm: [round(v * 1e6) for v in totals[arm][timer + "_ms"]] for arm in arms}
        rows[timer] = dict(total=compare_runs(totals_ns.get), queries=cases_by_key)
    return rows


def replay(root, oracle):
    digest, pre_gate = CAPTURES[root.name]
    capture = inventory(root, digest)
    boot = (root / "boot").read_text().strip()
    bins = [tuple(line.split()) for line in (root / "bins").read_text().splitlines()]
    result = dict(archive_sha256=capture["archive_sha256"], boot=boot)
    totals = Counter()
    if "partial" in capture:
        result["partial"] = check_partial(root, capture)
    if root.name == "shared-layout-v4":
        prior = DATA / "shared-layout-v3"
        inventory(prior, CAPTURES[prior.name][0])
        require((prior / "boot").read_text().strip() == boot, "different comparison boot")
    for suite in SUITES:
        path = root / suite
        meta = load(path / "setup.json")
        baseline = load(DATA / "shared-layout-v1" / suite / "setup.json")
        require(meta["suite"] == "synthetic:" + suite and meta["boot"] == boot, "wrong suite or boot")
        for k in ("source_sha256", "triples", "query_sha256"):
            require(meta[k] == baseline[k], "different synthetic input")
        check_programs(meta, capture["programs"], bins)
        summary = report(path, pre_gate=pre_gate)
        totals.update(answer_counts(summary, meta["query_sha256"], oracle))
        records = list(map(json.loads, samples(path).splitlines()))
        totals["builds"] += sum(b["builds"] for b in summary["builds"].values())
        totals["ordered_row_comparisons"] += check_frames(path, records)
        quantities, cases = occurrences(records)
        summary["relative_to_main"] = controls(summary["builds"], quantities)
        if root.name in CONTRASTS:
            summary["contrasts"] = contrasts(CONTRASTS[root.name], meta, summary, quantities, cases)
        if root.name == "shared-layout-v4":
            compared = ("main", "cap500", "cap1000")
            old = {r["arm"]: r["files"] for r in map(json.loads, samples(prior / suite).splitlines())
                   if r["kind"] == "build" and r["arm"] in compared}
            require(len(old) == len(compared) and
                    all(r["files"] == old[r["arm"]] for r in records
                        if r["kind"] == "build" and r["arm"] in compared), "cross-panel store drift")
            summary["same_files_as_v3"] = list(compared)
            summary["cap_replicates"] = cap_replicates(cases, quantities, meta)
        if root.name == "shared-layout-v5":
            summary["permutation_savings"] = lane_savings(records)
        builds = summary["builds"]
        summary["joint_median_wins"] = [arm for arm, cost in builds.items()
            if cost["store_bytes"] < builds["main"]["store_bytes"]
            and cost["triples_per_s"] > builds["main"]["triples_per_s"]
            and all(summary[t][arm]["sum_query_medians_ms"] < summary[t]["main"]["sum_query_medians_ms"]
                    for t in TIMERS)]
        result[suite] = summary
    result["totals"] = totals
    return result


def original(oracle):
    totals = Counter()
    for suite in SUITES:
        path = DATA / "shared-layout-v1" / suite
        meta = load(path / "setup.json")
        totals.update(answer_counts(report(path), meta["query_sha256"], oracle))
    return totals


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("panel", choices=CAPTURES)
    args = parser.parse_args()
    oracle = expected()
    result = replay(DATA / args.panel, oracle)
    result["shared-layout-v1"] = original(oracle)
    print(json.dumps(result, indent=2))
