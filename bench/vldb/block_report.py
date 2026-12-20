#!/usr/bin/env python3
"""Audit fresh starts, then reduce only complete, comparable suites."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import re
import statistics as stats

from run_queries import load_queries


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def sha(value):
    return isinstance(value, str) and re.fullmatch("[a-f0-9]{64}", value) is not None


def answer(value):
    return (isinstance(value, list) and len(value) == 2 and type(value[0]) is int
            and 0 <= value[0] <= 16_000_000 and sha(value[1]))


def query_hashes(queries):
    hashes = {k: hashlib.sha256(q.encode()).hexdigest() for k, q in queries}
    require(hashes and len(hashes) == len(queries), "need unique query labels")
    return hashes


def order(peer):
    """A process never spans blocks. Both arms start in each position equally often."""
    arms = ["triplelight", peer] if peer else ["triplelight"]
    return [arms if i % 2 == 0 else arms[::-1] for i in range(12 if peer == "six" else 6)]


def reference(receipt, info, results, hashes, base_hash):
    """Join saved load and answer receipts by content, never by timing or name alone."""
    require(receipt["dataset"] == info["dataset"] and receipt["dataset"], "different dataset")
    require(sha(receipt["input_sha256"]) and receipt["input_sha256"] == info["input_sha256"],
            "different source bytes")
    require(receipt["manifest_sha256"] == base_hash and sha(base_hash), "different store")
    require(info["queries_sha256"] == hashes and results.keys() == hashes.keys(), "different workload")
    expected = {k: results[k]["rows_sha256"] for k in hashes}
    require(all(map(answer, expected.values())), "invalid reference answers")
    return dict(dataset=receipt["dataset"], input_sha256=receipt["input_sha256"], answers=expected)


def load_reference(files, hashes, base_hash):
    if not files:
        return None
    return reference(*(json.loads(p.read_text()) for p in files), hashes, base_hash)


def validate_layouts(meta):
    """Require byte-identical common files in the two sealed disk bases."""
    files = meta["layouts"]
    require(files.keys() == {"four", "six"}, "missing layout receipts")
    common = {"dictionary.unified", "spo", "pso", "pos", "osp"}
    for label, manifest in [("four", "manifest_sha256"), ("six", "peer_store_sha256")]:
        expected = common | {"MANIFEST"} | ({"sop", "ops"} if label == "six" else set())
        require(files[label].keys() == expected, "different permutations")
        for entry in files[label].values():
            require(sha(entry["sha256"]) and type(entry["bytes"]) is int and entry["bytes"] > 0,
                    "invalid layout file")
        require(files[label]["MANIFEST"]["sha256"] == meta[manifest], "different layout manifest")
    require(meta["manifest_sha256"] != meta["peer_store_sha256"], "identical layout manifests")
    require(all(files["four"][k] == files["six"][k] for k in common), "common file changed")
    require(meta["binaries"]["six"] == meta["binaries"]["triplelight"], "different layout binaries")


def layout_interval(ratios):
    """A5. Exponentiate a paired 90% t interval on log suite-time ratios."""
    require(len(ratios) == 12 and min(ratios) > 0, "need all twelve pairs")
    logs = [math.log(r) for r in ratios]
    mu = stats.mean(logs)
    # t(11) at 0.95, tested by integrating the density after x = sqrt(11) tan(theta).
    radius = 1.795884818703669 * stats.stdev(logs) / math.sqrt(12)
    low, high = math.exp(mu - radius), math.exp(mu + radius)
    return dict(six_over_four=math.exp(mu), low90=low, high90=high,
                inside_margin=0.90 < low and high < 1.10)


def distribution(data):
    require(len(data) in (6, 12) and min(data) > 0, "expected six or twelve positive observations")
    q1, median, q3 = stats.quantiles(data, n=4, method="inclusive")
    return dict(samples=data, median=median, q1=q1, q3=q3, iqr=q3 - q1, low=min(data), high=max(data))


def compare(times, names):
    series = {k: distribution([sum(block[q] for q in names) / 1e6 for block in blocks])
              for k, blocks in times.items()}
    summary = dict(requests=len(names), suite_ms=series)
    if len(times) == 2:
        a, b = times.values()
        summary["ratio_of_sums"] = distribution([sum(y[q] for q in names) / sum(x[q] for q in names)
                                                 for x, y in zip(a, b)])
        summary["geomean_ratio"] = distribution([stats.geometric_mean(y[q] / x[q] for q in names)
                                                 for x, y in zip(a, b)])
    return summary


def validate(meta, hashes):
    require(meta["format"] == "paired-suites-v1" and meta["stats"] is True, "unknown protocol")
    require(meta["suite"] == list(hashes) and meta["query_sha256"] == hashes, "suite changed")
    require(sha(meta["manifest_sha256"]), "bad manifest")
    peer = meta["peer"]
    mode = meta["mode"]
    require(mode in ("http", "owned", "ids") and peer in (None, "oxigraph", "qlever", "fuseki", "six"), "bad arms")
    require(not (peer and mode == "ids" or peer in ("qlever", "fuseki", "six") and mode != "http"), "different interfaces")
    schedule = order(peer)
    require(meta["order"] == schedule and set(meta["binaries"]) == set(schedule[0]), "unbalanced arms")
    for k, v in meta["binaries"].items():
        if k == "qlever":
            from engines.measure import QLEVER
            require(v == QLEVER, "different image")
        else:
            require(sha(v), "bad executable digest")
    if peer == "six":
        validate_layouts(meta)
        require(meta.get("rechecked") is True, "missing layout postcheck")
    if peer == "fuseki":
        require(sha(meta["fuseki_sha256"]), "missing server jar")
    if peer:
        require(sha(meta["peer_store_sha256"]), "missing peer store identity")
    if meta["budget"] is not None:
        limit = meta["cache_mib"] * 2 * 1024**2
        require(type(limit) is int and limit > 0 and meta["budget"] == {
            "memory.max": limit, "memory.swap.max": 0, "memory.oom.group": 1}, "inconsistent cap")
        require(meta["boot"] and meta["cpu_affinity"] and meta["rayon_threads"], "missing host controls")
    else:
        require(meta["cache_mib"] == 6144, "unexpected uncapped cache")
    return schedule


def sample_ok(sample, mode, arm):
    require(answer(sample["answer"]), "bad typed answer")
    require(type(sample["ns"]) is int and sample["ns"] > 0, "missing time")
    require(type(sample["bytes"]) is int and 0 < sample["bytes"] <= 4 << 30 and sha(sample["wire_sha256"]),
            "invalid response receipt")
    if mode != "http":
        require(type(sample["drop_ns"]) is int and sample["drop_ns"] >= 0, "missing destructor time")
    if arm == "qlever":
        state = sample["cache_after_clear"]
        require("num-results-unpinned" in state and all(type(n) is int and n == 0 for n in state.values()),
                "cache not empty")


def reduce_starts(meta, rows, hashes, expected=None):
    schedule = validate(meta, hashes)
    starts = [(i, arm) for i, block in enumerate(schedule) for arm in block]
    require([(r["block"], r["arm"]) for r in rows] == starts, "missing or reordered start")
    require(meta["reference"] == expected, "reference receipts changed or missing")
    times = {arm: [] for arm in schedule[0]}
    seen = {}
    if expected is not None:
        for q, value in expected["answers"].items():
            require(seen.setdefault(hashes[q], value) == value, "inconsistent repeated reference")
    failures = []
    calls = [(i, q) for i in range(2) for q in hashes]
    for row in rows:
        arm = row["arm"]
        start = dict(block=row["block"], arm=arm)
        if row["outcome"] != "complete":
            failures.append(dict(start, error=row["outcome"]))
            continue
        if meta["budget"] is not None:
            r = row["resources"]
            require(r["oom"] == r["oom_kill"] == 0 and r["peak_bytes"] > 0, "resource failure")
            controls = meta["budget"].copy()
            if arm == "qlever":
                del controls["memory.oom.group"]  # managed by Docker
            require(row["controls"] == controls, "different effective limits")
            require(row["cpus"] == meta["cpu_affinity"], "different CPUs")
        require([(s["sample"], s["name"]) for s in row["samples"]] == calls, "bad sweep order")
        block = {}
        for s in row["samples"]:
            sample_ok(s, meta["mode"], arm)
            name = s["name"]
            if seen.setdefault(hashes[name], s["answer"]) != s["answer"]:
                failures.append(dict(start, error="answer_mismatch", name=name, sample=s["sample"]))
            if s["sample"] == 1:
                block[name] = s["ns"]
        times[arm].append(block)
    out = dict(complete=not failures, failures=failures, mode=meta["mode"], peer=meta["peer"],
               controlled=meta["budget"] is not None, referenced=expected is not None)
    if failures:
        return out
    unique = {}
    for name, key in hashes.items():
        unique.setdefault(key, name)
    per_query = {}
    for name in hashes:
        ms = {arm: distribution([b[name] / 1e6 for b in blocks]) for arm, blocks in times.items()}
        result = dict(ms=ms, answer=seen[hashes[name]])
        if len(times) == 2:
            a, b = times.values()
            result["ratio"] = distribution([y[name] / x[name] for x, y in zip(a, b)])
        per_query[name] = result
    out.update(queries=per_query, all_labels=compare(times, list(hashes)),
               distinct_text=compare(times, list(unique.values())))
    if meta["peer"] == "six":
        out["layout_interval"] = layout_interval(out["all_labels"]["ratio_of_sums"]["samples"])
    return out


def audit(path, suite, files):
    meta = json.loads((path / "manifest.json").read_text())
    rows = [json.loads(r) for r in (path / "starts.jsonl").read_text().splitlines()]
    hashes = query_hashes(load_queries(suite))
    return reduce_starts(meta, rows, hashes, load_reference(files, hashes, meta["manifest_sha256"]))


def reference_option(p):
    p.add_argument("--reference", type=Path, nargs=3, metavar=("STORE_RECEIPT", "ENGINE_INFO", "ANSWERS"),
                   help="load provenance, independent engine metadata and typed answer report")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("suite")
    p.add_argument("path", type=Path)
    reference_option(p)
    args = p.parse_args()
    report = audit(args.path, args.suite, args.reference)
    print(json.dumps(report, indent=2, allow_nan=False))
    return int(not report["complete"])


if __name__ == "__main__":
    raise SystemExit(main())
