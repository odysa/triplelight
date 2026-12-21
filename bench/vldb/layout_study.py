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
    return {arm: dict(build_s=values, **{
        timer + "_ms": [fsum(median(ns) for ns in times[arm, timer, pos].values()) / 1e6
                        for pos in range(2)] for timer in TIMERS})
            for arm, values in by_arm.items()}


def controls(builds, quantities):
    """Keep all lower-is-better coordinates separate, including lost launches."""
    control = quantities["main"]
    results = {}
    for arm, values in quantities.items():
        metrics = {}
        for key, series in values.items():
            deltas = [round(a - b, 9) for a, b in zip(series, control[key], strict=True)]
            metrics[key] = {"paired_deltas": deltas,
                            "wins": sum(d < 0 for d in deltas), "losses": sum(d > 0 for d in deltas)}
        strict = builds[arm]["store_bytes"] < builds["main"]["store_bytes"] and all(
            v["wins"] == len(v["paired_deltas"]) for v in metrics.values())
        results[arm] = dict(metrics=metrics, improves_every_pair=strict)
    return results


def replay(root, oracle):
    digest, pre_gate = CAPTURES[root.name]
    capture = inventory(root, digest)
    boot = (root / "boot").read_text().strip()
    bins = [tuple(line.split()) for line in (root / "bins").read_text().splitlines()]
    result = dict(archive_sha256=capture["archive_sha256"], boot=boot)
    totals = Counter()
    if "partial" in capture:
        result["partial"] = check_partial(root, capture)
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
        summary["relative_to_main"] = controls(summary["builds"], occurrences(records))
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
