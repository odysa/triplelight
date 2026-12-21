#!/usr/bin/env python3
"""Verify the receipt and replay every live byte sample before reducing a build."""

import argparse
import gzip
import json
from pathlib import Path
import re

import hdt_layout as h
from verify_frames import BLOCK, HEADER, DIRECTORY, REFERENCE as DONOR, windows

SOURCE = {
    "dictionary.unified": h.DICTIONARY,
    "MANIFEST": h.REFERENCE,
    "spo": "1036247d079fa818b128cc45df0f753b096a3927790d35acd4428f385b41ffe1",
    "pos": "9273b825aad517ac5a0a81d9a6d2d7c41f305d1ec2f0d27ad802a14117fce476",
    "pso": "b6c0e858f4df29fcf4a2f0e84b11cc853936e1ad10a2f449a261de5fcbd4de95",
    "osp": "fce6e216f16ec708d72de68d4411ee4aef69851e62a4b54a51d245cd0a9fd721",
}
PICKS = dict(prefix=None, samples=512, width=2, seed=44)


def digest(value):
    h.require(re.fullmatch("[a-f0-9]{64}", value), "digest")


def phase(root, receipt, name):
    p = receipt[name]
    source = root / f"{name}.jsonl.gz"
    h.require(h.sha256(source) == p["samples_sha256"], "samples changed")
    peaks = h.Peaks()
    with gzip.open(source, "rt") as lines:
        for line in lines:
            peaks.observe(json.loads(line))
    for key, value in peaks.report().items():
        h.require(p[key] == value, "sample summary changed " + key)
    digest(p["log_sha256"])
    h.require(0 < p["wall_ns"] <= peaks.last and p["peak_rss"] > 0 and p["sample_interval_ms"] == 100
              and min(p["user_s"], p["sys_s"]) >= 0, "timing")
    h.require(p["status"] == 0 and p["low_space"] is False, "uncompleted phase")
    history = receipt["source_resident" if name == "build" else "verify_resident"]
    h.require(1 <= len(history) <= 3 and all(type(v) is int and v >= 0 for v in history)
              and all(history[:-1]) and (len(history) == 3 or not history[-1]), "eviction")
    return dict(cold=history[-1] == 0, seconds=p["wall_ns"] / 1e9, rss=p["peak_rss"],
                temporary=p["max_temporary"], total=p["max_allocated"], min_free=p["min_free"],
                biggest_gap_ms=p["max_gap_ns"] / 1e6)


def traffic(arm, profile, size):
    n = (h.TRIPLES + BLOCK - 1) // BLOCK
    pieces = profile["osp_calls"]
    borrowed = profile["borrowed_rows"]
    pos = profile["pos_bytes"]
    frames = profile["osp_frame_decodes"]
    h.require(profile["frames"] == n and all(type(v) is int and v >= 0 for v in profile.values()), "POS counts")
    h.require(pieces <= frames <= 2 * pieces and pieces <= n, "donor reads")
    h.require(pieces * BLOCK - borrowed in (0, -h.TRIPLES % BLOCK) and borrowed <= h.TRIPLES, "tail")
    h.require(27 * frames <= profile["osp_bytes"] <= (27 + 24 * BLOCK) * frames, "donor request bytes")
    h.require(size == HEADER.size + pos + DIRECTORY.size * n + 32, "POS bytes")
    local = pos - pieces * DONOR.size
    h.require(27 * (n - pieces) <= local <= (n - pieces) * (27 + 24 * BLOCK), "inline payload")
    h.require(not pieces or arm in ("shared", "combined"), "unexpected projection")
    return pos + profile["osp_bytes"]


def files(report):
    arm = report["arm"]
    snapshot = report["files"]
    h.require(set(snapshot) == set(SOURCE), "order set")
    for name, item in snapshot.items():
        digest(item["sha256"])
        h.require(type(item["bytes"]) is int and item["bytes"] > 0, "file size")
        if arm == "control" or name == "dictionary.unified" or (arm == "shared" and name != "MANIFEST" and name != "pos"):
            h.require(item["sha256"] == SOURCE[name], "source mismatch " + name)
    size = sum(row["bytes"] for row in snapshot.values())
    h.require(size == report["bytes"], "size")
    frames = (h.TRIPLES + BLOCK - 1) // BLOCK
    picked = [i for window in windows(frames, **PICKS) for i in window]
    count = sum(min(BLOCK, h.TRIPLES - i * BLOCK) for i in picked)
    h.require(report["ordinal_selection"] == PICKS, "selection drift")
    for (name, magic), data in zip(h.formats(arm).items(), report["orders"], strict=True):
        h.require(data["order"] == name and data["rows"] == h.TRIPLES and data["full"] is False and
                  data["checked_blocks"] == len(picked) and data["checked_rows"] == count, "coverage")
        h.require(data["formats"] == ["RDFIDX05", magic] and snapshot[name]["magic"] == magic, "encoding")
        digest(data["checked_sha256"])
        a, b = data["identities"]
        digest(a)
        digest(b)
        if snapshot[name]["sha256"] == SOURCE[name]:
            h.require(a == b, "reference directory changed")
    return size


def inspect(root):
    report = json.loads((root / "receipt.json").read_bytes())
    arm = report["arm"]
    h.require(report["format"] == "wdbench-hdt-layout-v1" and report["complete"] is True, "unfinished import")
    h.require(arm in h.ARMS and report["build_env"] == h.env_for(arm), "flags")
    h.require(report["workers"] == 1 and report["verify_cache_mib"] == 128 and
              report["sampling_columns"] == list(h.COLUMNS), "protocol")
    variant = h.HERE / "wdbench/variant.json"
    h.require(report["variant_sha256"] == h.sha256(variant) and report["variant"] == "derived-55-v1"
              and report["original"] == h.REFERENCE and report["triples"] == h.TRIPLES and
              report["source_sha256"] == json.loads(variant.read_bytes())["hdt_sha256"], "source graph")
    h.require(set(report["binaries"]) == {"triplelight-import-hdt", "triplelight"}, "tools")
    for value in report["binaries"].values():
        digest(value)
    size = files(report)
    cold = traffic(arm, report["pos_traffic"], report["files"]["pos"]["bytes"])
    build = phase(root, report, "build")
    verify = phase(root, report, "verify")
    metrics = dict(arm=arm, bytes=size, bytes_per_triple=size / h.TRIPLES, pos_scan_bytes=cold,
                   triples_per_second=h.TRIPLES / build["seconds"], build=build, verify=verify)
    return report, metrics


def compare(roots):
    invariant = {}
    metrics = []
    for root in roots:
        report, row = inspect(root)
        arm = row["arm"]
        for key in ("boot", "kernel", "binaries"):
            h.require(invariant.setdefault(key, report[key]) == report[key], key + " changed")
        for data in report["orders"]:
            name = data["order"]
            probe = data["checked_sha256"], data["identities"][0]
            h.require(invariant.setdefault(name, probe) == probe, "different ordinal answers")
            file = report["files"][name]
            key = name, file["magic"]
            h.require(invariant.setdefault(key, file) == file, "different " + name + " build")
        h.require(invariant.setdefault(("layout", arm), report["files"]) == report["files"], "repeat drift")
        metrics.append(row)
    return metrics


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs", nargs="+", type=Path)
    print(json.dumps(compare(parser.parse_args().runs), sort_keys=True, indent=2))
