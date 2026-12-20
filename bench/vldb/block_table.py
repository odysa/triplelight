#!/usr/bin/env python3
"""Replay related block directories against external answers, retaining failed attempts."""
import argparse
from collections import Counter
import json
from pathlib import Path

from block_report import audit, require


def compact(result, peer):
    """Timing estimates are defined only for complete paired blocks."""
    if not result["complete"]:
        failures = result["failures"]
        return dict(failures=dict(Counter(x["error"] for x in failures)),
                    affected=sorted({x["name"] for x in failures if "name" in x}))
    labels = result["all_labels"]
    unique = result["distinct_text"]
    row = dict(requests=labels["requests"], texts=unique["requests"],
               median_ms={k: v["median"] for k, v in labels["suite_ms"].items()})
    if peer:
        ratio = labels["geomean_ratio"]
        wins = sum(q["ratio"]["median"] > 1 for q in result["queries"].values())
        row.update(lower_paired_median=wins, ratio_of_sums=labels["ratio_of_sums"]["median"],
                   geometric_ratio=ratio["median"], geometric_range=[ratio["low"], ratio["high"]],
                   distinct_geometric_ratio=unique["geomean_ratio"]["median"])
    return row


def table(paths, references):
    """Join on dataset, never on directory names. Never pool starts across reports."""
    require(paths and references, "no experiments or references")
    inputs = {}
    for suite, receipt, info, answers in references:
        key = json.loads(receipt.read_bytes())["dataset"]
        require(key not in inputs, "duplicate dataset")
        inputs[key] = (suite, [receipt, info, answers])
    matrix, seen, used = {}, {}, set()

    def same(key, value):
        require(seen.setdefault(key, value) == value, f"different {key}")

    for path in paths:
        require(path.name and path.name not in matrix, "duplicate or missing experiment name")
        meta = json.loads((path / "manifest.json").read_bytes())
        require(meta["budget"] and meta["reference"], "expected controlled and referenced blocks")
        dataset = meta["reference"]["dataset"]
        require(dataset in inputs, "missing reference")
        used.add(dataset)
        suite, files = inputs[dataset]
        result = audit(path, str(suite), files)
        require(json.loads((path / "summary.json").read_bytes()) == result, "summary changed")
        for field in ("boot", "kernel", "cpu_affinity", "rayon_threads", "budget", "cache_mib", "verifier"):
            same(field, meta[field])
        peer = meta["peer"]
        if peer:
            same(("store", dataset, peer), meta["peer_store_sha256"])
        if peer == "fuseki":
            same("Fuseki jar", meta["fuseki_sha256"])
        for arm, binary in meta["binaries"].items():
            api = "http" if meta["mode"] == "http" else "embedded"
            same(("binary", arm, api), binary)
        matrix[path.name] = dict(dataset=dataset, mode=meta["mode"], peer=peer, complete=result["complete"],
                                 **compact(result, peer))
    require(used == set(inputs), "unused reference")
    return matrix


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reference", action="append", type=Path, nargs=4, required=True,
                        metavar=("QUERIES", "STORE_RECEIPT", "ENGINE_INFO", "ANSWERS"))
    parser.add_argument("reports", type=Path, nargs="+")
    args = parser.parse_args()
    matrix = table(args.reports, args.reference)
    print(json.dumps(matrix, indent=2, allow_nan=False))
    return int(not all(row["complete"] for row in matrix.values()))


if __name__ == "__main__":
    raise SystemExit(main())
