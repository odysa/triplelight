#!/usr/bin/env python3
"""Validate paired build receipts, then compare full cold and warm answer cohorts."""
import argparse
from collections import Counter, defaultdict
import gzip
from hashlib import sha256
import json
from math import ceil, isclose
from pathlib import Path
from statistics import median

from layout_trials import (CAPS, FILES, NAMES, PROFILES, check_pair, formats, load_queries,
                          measure_pos_requests, parity, require, schedule, settings)


def verify_build(row, triples, ledger):
    name = row["arm"]
    files = row["files"]
    require(set(files) == set(FILES), "wrong permutations")
    require(all(f["bytes"] > 0 and len(bytes.fromhex(f["sha256"])) == 32 for f in files.values()),
            "invalid file receipt")
    total = sum(f["bytes"] for f in files.values())
    require(row["store_bytes"] == total and isclose(row["bytes_per_triple"], total / triples),
            "invalid size")
    require(row["wall_s"] > 0 and isclose(row["triples_per_s"], triples / row["wall_s"]), "invalid throughput")
    require(row["samples"] > 0 and row["sample_period_ms"] > 0
            and row["peak_allocated_bytes"] >= row["peak_temporary_bytes"] >= 0, "invalid scratch measurement")
    require(row["verify"]["label"] == name == row["label"] and row["verify"]["wall_s"] > 0, "missing verification")
    parity(ledger, name, files)


def build_summary(rows, triples):
    return dict(builds=len(rows), bytes_per_triple=rows[0]["store_bytes"] / triples,
                store_bytes=rows[0]["store_bytes"], pos_bytes=rows[0]["files"]["pos"]["bytes"],
                triples_per_s=triples / median(r["wall_s"] for r in rows),
                median_cpu_s=median(r["cpu_s"] for r in rows),
                median_verify_s=median(r["verify"]["wall_s"] for r in rows),
                **{key: max(r[key] for r in rows)
                   for key in ("peak_rss_bytes", "peak_allocated_bytes", "peak_temporary_bytes")})


def query_summary(rows, clock, common):
    ok = [r for r in rows if r["query"] in common]
    result = dict(attempts=len(rows), outcomes=dict(Counter(r["status"] for r in rows)))
    if not ok:
        return result
    times = sorted(r[clock] for r in ok)
    elapsed = sum(r["wall_ns"] for r in ok)
    by_query = defaultdict(list)
    for row in ok:
        by_query[row["query"]].append(row[clock])
    cases = {k: median(v) / 1e6 for k, v in by_query.items()}
    result.update(query_ms=cases, sum_query_medians_ms=sum(cases.values()),
                  serial_qps=len(ok) * 1e9 / elapsed,
                  peak_worker_bytes=max(r["hwm_bytes"] for r in ok),
                  read_bytes=sum(r["io_delta"] for r in ok),
                  **{f"p{p}_ms": times[ceil(p * len(times) / 100) - 1] / 1e6 for p in (50, 95, 99)})
    if not ok[0]["repeat"]:
        result["serial_qps_with_startup"] = len(ok) * 1e9 / (elapsed + sum(r["startup_ns"] for r in ok))
    return result


def sequence(meta, *, pre_gate=False):
    policies = meta["policies"]
    names = list(policies)
    require(names and names[0] == "main" and set(meta["releases"]) == set(names), "missing baseline")
    expected = {name: settings(name) for name in names}
    if pre_gate:
        # The archived POS trials predate the V5 switch and per-build
        # format field. Require an independent physical audit instead.
        require(meta.get("frame_windows", 0) > 0 and "packing_control" not in names
                and "packing" not in names, "incompatible pre-gate format")
        for stages in expected.values():
            for stage in stages.values():
                del stage["TL_FAST_V5"]
    if "settings" in meta or pre_gate or not set(names) <= {"main", "control", "shared", "transpose", "packing"}:
        require(meta.get("settings") == expected, "unexpected environment switches")
    check_pair(meta["releases"])
    tools = {}
    for name, config in policies.items():
        require(tuple(config) == NAMES[name], "unexpected policy")
        release = meta["releases"][name]
        require(tools.setdefault(config[0], release) == release, "executable substitution")
    count = len(meta["builds"]) // (2 * len(names))
    require(count and meta["builds"] == [list(e) for e in schedule(names, count)], "bad build order")
    require(meta["runs"] > 0 and meta["query_blocks"] >= 0 and meta["triples"] > 0, "invalid controls")
    return names


def read_samples(meta, records, *, pre_gate=False):
    names = sequence(meta, pre_gate=pre_gate)
    ledger, builds, answers = {}, defaultdict(list), {}
    for block, arm in meta["builds"]:
        row = next(records, None)
        require(row and (row["kind"], row["block"], row["arm"]) == ("build", block, arm), "missing build")
        if pre_gate:
            require("formats" not in row, "unexpected pre-gate format field")
        elif "settings" in meta:
            require(row.get("formats") == formats(arm), "incorrect physical format")
        verify_build(row, meta["triples"], ledger)
        builds[arm].append(row)
    summary = dict(builds={name: build_summary(rows, meta["triples"]) for name, rows in builds.items()})
    if not meta["query_blocks"]:
        require(next(records, None) is None, "unexpected queries")
        return summary
    queries = list(meta["query_sha256"])
    require(queries, "no requests")
    common = set(queries)
    groups = defaultdict(lambda: defaultdict(list))
    for mode in ("ids", "http"):
        clock = mode + "_ns"
        for block, arm in schedule(names, meta["query_blocks"]):
            for query in queries:
                previous = 0
                for rep in range(meta["runs"] + 1):
                    row = next(records, None)
                    require(row and (row["kind"], row["mode"], row["block"], row["arm"], row["query"], row["repeat"])
                            == ("query", mode, block, arm, query, rep), "missing or reordered query")
                    require(row["resident_bytes"] == 0, "store pages remained resident")
                    require(row["status"] not in ("mismatch", "invalid_answer"), "wrong answer")
                    if row["status"] == "ok":
                        key = row["typed"]
                        require(row["start"] == 1 and 0 < row[clock] <= row["wall_ns"] and row["startup_ns"] > 0,
                                "broken worker or clock")
                        require(len(key) == 2 and type(key[0]) is int and 0 <= key[0] <= meta["max_rows"]
                                and len(bytes.fromhex(key[1])) == 32 and row.get("id_rows", key[0]) == key[0],
                                "bad answer")
                        require(answers.setdefault(query, key) == key, "typed bag drift")
                        require(row["read_bytes"] >= previous, "decreasing physical reads")
                        row["io_delta"] = row["read_bytes"] - previous
                        previous = row["read_bytes"]
                    else:
                        common.discard(query)
                    groups[mode, "warm" if rep else "cold"][arm].append(row)
    require(next(records, None) is None, "unexpected extra sample")
    summary.update(common=sorted(common), excluded=sorted(set(queries) - common), typed=answers)
    for (mode, phase), runs in groups.items():
        summary[mode + "_" + phase] = {k: query_summary(v, mode + "_ns", common) for k, v in runs.items()}
    return summary


def validate_requests(name, stats, blocks):
    """Application requests inferred from the directory and payload descriptors."""
    from verify_frames import BLOCK, REFERENCE
    gap = int(settings(name)["query"].get("TL_POS_COALESCE_BYTES", 0))
    fields = {"frames", "pos_bytes", "osp_calls", "osp_bytes", "merged", "gap"}
    require(isinstance(stats, dict) and set(stats) == fields
            and all(type(v) is int and v >= 0 for v in stats.values()), "invalid full-scan fields")
    calls = stats["osp_calls"]
    largest = 27 + BLOCK * 24
    require(stats["frames"] == blocks and stats["gap"] == gap
            and REFERENCE.size * blocks <= stats["pos_bytes"] <= largest * blocks
            and stats["merged"] <= calls <= blocks * CAPS.get(name, 2000) // 1000
            and stats["merged"] + calls <= 2 * blocks
            and calls <= stats["osp_bytes"] <= 2 * largest * calls
            and (gap or name in CAPS or not stats["merged"]), "invalid full-scan POS requests")


def validate_frames(frames, meta, sample_count):
    from verify_frames import BLOCK, windows
    require(set(frames) == set(meta["policies"]) - {"main"}, "missing decoded comparison")
    triples = meta["triples"]
    blocks = (triples + BLOCK - 1) // BLOCK
    selected = [i for part in windows(blocks, None, sample_count, 2, 44) for i in part]
    rows = sum(min(BLOCK, triples - i*BLOCK) for i in selected)
    seen = {}
    for name, checks in frames.items():
        require([x["order"] for x in checks] == list(FILES[2:]), "missing decoded order")
        for result in checks:
            require(result["rows"] == triples and result["checked_rows"] == rows
                    and result["checked_blocks"] == len(selected) and result["full"] == (len(selected) == blocks),
                    "invalid frame coverage")
            format_id = formats(name)[result["order"]]
            require(result["formats"] == ["RDFIDX05", format_id], "layout control did not take effect")
            if result["order"] == "pos" and measure_pos_requests(name, frames):
                validate_requests(name, result.get("full_scan"), blocks)
            else:
                require("full_scan" not in result, "unexpected full-scan requests")
            digest = result["checked_sha256"]
            require(len(bytes.fromhex(digest)) == 32 and seen.setdefault(result["order"], digest) == digest,
                    "decoded ID mismatch")

    if CAPS.keys() & frames.keys() and {"direct", "direct_coalesced"} <= frames.keys():
        before = frames["direct"][-1]["full_scan"]
        after = frames["direct_coalesced"][-1]["full_scan"]
        require(before["pos_bytes"] == after["pos_bytes"]
                and before["osp_calls"] == after["osp_calls"] + after["merged"]
                and 0 <= after["osp_bytes"] - before["osp_bytes"] <= after["gap"] * after["merged"],
                "inconsistent coalesced reads")
    for measured, control in PROFILES.items():
        if measured in frames:
            require(frames[measured] == frames.get(control), f"{measured} changed {control} frame audit")


def samples(root):
    """Storage compression leaves the sealed sample stream unchanged."""
    raw = root / "samples.jsonl"
    packed = root / "samples.jsonl.gz"
    require(raw.is_file() != packed.is_file(), "missing or ambiguous sample stream")
    return raw.read_bytes() if raw.is_file() else gzip.decompress(packed.read_bytes())


def report(root, *, pre_gate=False):
    seals = json.loads((root / "complete.json").read_bytes())
    base = {"samples.jsonl", "setup.json"}
    require(set(seals) in [base, base | {"frames.json"}], "incomplete receipt")
    records = samples(root)
    for name, expected in seals.items():
        data = records if name == "samples.jsonl" else (root / name).read_bytes()
        require(sha256(data).hexdigest() == expected, "changed receipt")
    meta = json.loads((root / "setup.json").read_bytes())
    require(meta["format"] == "layout-ablation-v1" and meta["boot"], "invalid manifest")
    windows = meta.get("frame_windows", 0)
    require(isinstance(windows, int) and windows >= 0 and ("frames.json" in seals) == bool(windows),
            "missing frame check")
    if windows:
        frames = json.loads((root / "frames.json").read_bytes())
        validate_frames(frames, meta, windows)
    pins = {name: sha256(" ".join(s.splitlines()).encode()).hexdigest()
            for name, s in load_queries(meta["suite"])}
    require(list(pins.items()) == list(meta["query_sha256"].items()), "workload drift")
    summary = read_samples(meta, map(json.loads, records.splitlines()), pre_gate=pre_gate)
    if windows:
        from verify_frames import DIRECTORY, HEADER
        for name, checks in frames.items():
            if measure_pos_requests(name, frames):
                stats = checks[-1]["full_scan"]
                build = summary["builds"][name]
                require(stats["pos_bytes"] + DIRECTORY.size * stats["frames"] + HEADER.size + 32 == build["pos_bytes"],
                        "unexpected POS payload length")
                build["full_scan"] = stats
    return summary


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    print(json.dumps(report(p.parse_args().root), indent=2))
