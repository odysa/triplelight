#!/usr/bin/env python3
"""Validate adaptive storage, byte-preserving V5 controls and complete row checks."""

import argparse
from collections import defaultdict
import csv
import gzip
import json
from pathlib import Path
from statistics import median

if __package__:
    from .v5_replay import ARMS
    from .verify_frames import check
else:
    from v5_replay import ARMS
    from verify_frames import check


ORDERS = ("spo", "osp", "pos", "pso")
CODECS = ("v5", "gap", "dict", "all")
VARIANTS = (*CODECS, "transpose", "share", "scatter", "combined")
SWITCHES = dict(v5=("off", "off"), gap=("off", "gap"), dict=("off", "dict"), all=("off", "all"),
                transpose=("transpose", "off"), share=("share", "off"),
                scatter=("transpose", "all"), combined=("share", "all"))
INPUTS = ("bsbm", "grid", "lubm", "single")
DATASETS = ("lubm", "bsbm", "wd")
BLOCKS = 1024


def frame_sizes(rows):
    sizes = {}
    seen = set()
    for row in rows:
        key = row["dataset"], row["order"], row["variant"]
        case = (*key, int(row["round"]))
        check(case not in seen, "duplicate frame trial")
        seen.add(case)
        check(int(row["rows"]) == BLOCKS * 256 and int(row["frames"]) == BLOCKS, "wrong sample size")
        shape = tuple(int(row[f]) for f in ("index_bytes", "gap_lanes", "dict_lanes"))
        check(sizes.setdefault(key, shape) == shape, "nondeterministic encoding decision")
        check(row["variant"] in ("gap", "all") or shape[1] == 0, "unexpected gap lane")
        check(row["variant"] in ("dict", "all") or shape[2] == 0, "unexpected dictionary lane")
    check(seen == {(s, o, c, r) for s in DATASETS for o in ORDERS for c in CODECS for r in range(8)},
          "missing frame experiment")
    for s in DATASETS:
        for o in ORDERS:
            v5, gap, dictionary, both = (sizes[s, o, c][0] for c in CODECS)
            check(both <= min(gap, dictionary) <= max(gap, dictionary) <= v5, "size bound violated")
    return {key: value[0] for key, value in sizes.items()}


def store_sizes(builds):
    outputs = {}
    identities = {}
    controls = set()
    for build in builds:
        suite, arm = build["suite"], build["variant"]
        key = suite, arm
        check(key not in outputs and build["status"] == build["oracle"]["status"] == "ok",
              "failed or duplicate build")
        check((build["share"], build["adaptive"]) == SWITCHES[arm], "wrong writer options")
        controls.add((build["boot_sha256"], build["binary_sha256"]))
        files = build["files"]
        check(set(files) == {"MANIFEST", "dictionary.unified", *ORDERS}, "incomplete file inventory")
        check(files["dictionary.unified"]["sha256"] == build["oracle"]["dictionary_sha256"],
              "dictionary verification drift")
        size = sum(item["bytes"] for item in files.values())
        check(size == build["store_bytes"] and build["rows"] == 65537, "store size mismatch")
        proof = build["oracle"]["comparisons"]
        check([c["order"] for c in proof] == list(ORDERS)
              and all(c["full"] and c["checked_rows"] == 65537 and c["checked_blocks"] == 257 for c in proof),
              "incomplete row comparison")
        adaptive = arm in ("all", "dict", "gap", "combined", "scatter")
        for c in proof:
            version = "RDFIDX06" if adaptive else "RDFIDX05"
            if c["order"] == "pos" and arm in ("share", "transpose", "scatter", "combined"):
                version = "RDFPOS02" if adaptive else "RDFPOS01"
            check(c["formats"] == ["RDFIDX05", version], "arm built the wrong index version")
        signature = (build["source_sha256"], files["dictionary.unified"],
                     *(c["checked_sha256"] for c in proof))
        check(identities.setdefault(suite, signature) == signature, "input, dictionary or ordered row drift")
        outputs[key] = size
    check(len(controls) == 1, "changed boot or binary within build panel")
    check(set(outputs) == {(s, a) for s in INPUTS for a in VARIANTS}, "incomplete build panel")
    return {s: {a: round(outputs[s, a] / 65537, 6) for a in VARIANTS} for s in INPUTS}


def compare_builds(builds, replay):
    expected = store_sizes(builds)
    check(store_sizes(replay) == expected, "different store bytes on replay")
    original = {(r["suite"], r["variant"]): r for r in builds}
    check(builds[0]["binary_sha256"] != replay[0]["binary_sha256"], "identical executable")
    for current in replay:
        previous = original[current["suite"], current["variant"]]
        for key in ("source_sha256", "share", "adaptive", "rows", "files", "oracle"):
            check(current[key] == previous[key], f"different {key} on replay")
    return expected


def gated_replay(builds, gated, receipt):
    check(receipt.get("status") == "ok" and receipt["compiled"] == ["triplelight", "triplelight_storage"],
          "missing fresh storage and CLI compilation")
    plain = [r for r in gated if r["fast_v5"] == 0]
    compare_builds(builds, plain)
    baseline = {(r["suite"], r["variant"]): r for r in plain if r["adaptive"] == "off"}
    expected = len(plain) + len(baseline)
    for row in gated:
        check(row["binary_sha256"] == receipt["binary_sha256"], "wrong compiled executable")
        check(row["formats"] == {o["order"]: o["formats"][1] for o in row["oracle"]["comparisons"]},
              "header drift")
        if row["fast_v5"] == 0:
            continue
        key = row["suite"], row["variant"]
        check(row["fast_v5"] == 1 and key in baseline, "unexpected fast V5 control")
        reference = baseline.pop(key)
        fields = ("source_sha256", "boot_sha256", "files", "store_bytes", "oracle", "status", "adaptive", "share")
        check(all(row[f] == reference[f] for f in fields), "V5 controls disagree")
    check(not baseline and len(gated) == expected, "incomplete off/on controls")
    return dict(total=len(gated), fast_v5=len(gated) - len(plain), binary_sha256=receipt["binary_sha256"])


def v5_controls(rows, sizes, sources):
    clocks = defaultdict(lambda: [0, 0])
    memory = {}
    samples = {}
    probes = {}
    seen = set()
    for row in rows:
        suite, perm = row["label"], row["order"]
        rep, step = int(row["sequence"]), int(row["round"])
        key = suite, rep, step, perm
        check(key not in seen and row["arm"] == ARMS[rep], "repeated or mislabeled V5 control")
        seen.add(key)
        index = sources[suite]["indexes"][perm]
        check(index["header_directory_sha256"] == row["header_directory_sha256"], "different source")
        check(samples.setdefault((suite, perm), row["sample_sha256"]) == row["sample_sha256"], "input drift")
        probe = row["binary_sha256"], row["module_sha256"]
        check(probes.setdefault(row["arm"], probe) == probe, "changed V5 probe")
        check(int(row["frames"]) == BLOCKS and int(row["frame_bytes"]) + 36 * BLOCKS == sizes[suite, perm, "v5"],
              "wrong V5 payload size")
        rss = int(row["peak_rss_bytes"])
        check(memory.setdefault((suite, rep, perm), rss) == rss and rss > 0, "invalid process peak")
        times = clocks[suite, rep, step]
        for i, field in enumerate(("encode_ns", "decode_ns")):
            value = int(row[field])
            check(value > 0, "invalid clock")
            times[i] += value
    check(seen == {(s, i, j, p) for s in DATASETS for i in range(8) for j in range(8) for p in ORDERS},
          "incomplete V5 pairing")
    check(len(set(probes.values())) == 2, "identical probes")
    result = {}
    for s in DATASETS:
        summary = {}
        for i, name in enumerate(("encode", "decode")):
            times = {arm: [clocks[s, rep, j][i] / (4 * BLOCKS) for rep, label in enumerate(ARMS)
                           if arm == label for j in range(8)] for arm in ("before", "after")}
            changes = [100 * (b / a - 1) for a, b in zip(times["before"], times["after"])]
            summary[name] = dict(before_ns=round(median(times["before"]), 2),
                                 after_ns=round(median(times["after"]), 2),
                                 wins=sum(x < 0 for x in changes), pairs=len(changes),
                                 median_change_percent=round(median(changes), 2))
        summary["peak_rss_bytes"] = {
            a: median(v for (dataset, i, _), v in memory.items() if s == dataset and ARMS[i] == a)
            for a in ("before", "after")}
        result[s] = summary
    return result


def summary(root):
    sources = json.loads((root / "sources.json").read_bytes())
    with (root / "frames.csv").open() as stream:
        sizes = frame_sizes(csv.DictReader(stream))
    with gzip.open(root / "v5-pairs.csv.gz", "rt") as stream:
        controls = v5_controls(csv.DictReader(stream), sizes, sources)
    with (root / "builds.jsonl").open() as stream, gzip.open(root / "rebuilds.jsonl.gz", "rt") as replay:
        builds = list(map(json.loads, stream))
        stores = compare_builds(builds, list(map(json.loads, replay)))
    with gzip.open(root / "gated-builds.jsonl.gz", "rt") as stream:
        receipt = json.loads((root / "gated-build.json").read_bytes())
        gated = gated_replay(builds, list(map(json.loads, stream)), receipt)
    sampled = {s: {c: round(sum(sizes[s, o, c] for o in ORDERS) / (BLOCKS * 256), 6)
                   for c in CODECS} for s in DATASETS}
    return dict(sampled_index_bytes_per_triple=sampled, store_bytes_per_triple=stores, v5=controls,
                gated_replay=gated)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    print(json.dumps(summary(parser.parse_args().root), indent=2))
