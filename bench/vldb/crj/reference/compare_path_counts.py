#!/usr/bin/env python3
"""Check independent HDT cardinalities on the loaded store using sorted index scans."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import time

from closure_check import HERE, WD, cases, digest, manifest
from run import TRIPLES, graph, unique_object


def compare(args):
    suite = {c.key: c for c in cases(args.source, "full")}
    loop, fan = suite["paths/152"], suite["c2rpqs/304"]
    receipt = manifest([loop, fan], "oversize-sorted-index-v1") | graph(False)
    raw = args.reference.read_bytes()
    ref = json.loads(raw, object_pairs_hook=unique_object)
    for field in ("source_commit", "query_sha256", "dataset", "graph_variant", "mapping_sha256"):
        if ref[field] != receipt[field]:
            raise ValueError(f"mismatched {field}")
    if ref["hdt_sha256"] != receipt["source_hdt_sha256"] or ref["expected_triples"] != TRIPLES:
        raise ValueError("different HDT input or cardinality")
    if ref["sources"]["HdtPathCounts.java"] != digest((HERE / "HdtPathCounts.java").read_bytes()):
        raise ValueError("mismatched HDT checker")
    # The HDT program has already verified the syntax using Jena. Pass the
    # IRIs in their textual order without exporting the queries in a receipt.
    left, right = re.findall(r"<([^<>]+)>", loop.query.decode())
    extra, kind, k1, ancestor, k2, a2 = re.findall(r"<([^<>]+)>", fan.query.decode())
    if kind != k1 or kind != k2 or ancestor != a2:
        raise ValueError("the two paths have different predicates")
    receipt.update(reference_sha256=digest(raw),
                   source_sha256_counter=digest((WD / "examples/path_counts.rs").read_bytes()),
                   binary_sha256=digest(args.binary.read_bytes()), cache_mib=args.cache_mb,
                   store_manifest_sha256=digest((args.store / "MANIFEST").read_bytes()),
                   timestamp=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
    command = [args.binary, args.store, str(args.cache_mb), left, right, extra, kind, ancestor]
    wire = subprocess.check_output(command, timeout=args.timeout, text=True,
                                   env={**os.environ, "RAYON_NUM_THREADS": "1"})
    counts = {}
    expected = {"triples", "subjects", "objects", "shared", "domain", "blanks", "literals",
                "nonidentity", "joint_subjects", "direct_bound", "fan_total"}
    for line in wire.splitlines():
        key, number = line.split()
        if key in counts or key not in expected or not number.isdecimal():
            raise ValueError("invalid counter output")
        counts[key] = int(number)
    if set(counts) != expected or counts["triples"] != TRIPLES:
        raise ValueError("missing counter or wrong graph size")
    receipt["counts"] = counts
    receipt["rows"] = {loop.key: counts["domain"] + counts["nonidentity"], fan.key: counts["fan_total"]}
    receipt["mismatch"] = sorted(k for k, v in ref["counts"].items() if counts.get(k) != v)
    receipt["agrees"] = receipt["rows"] == ref["rows"] and not receipt["mismatch"]
    return receipt


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("store", "source", "binary", "reference", "output"):
        p.add_argument(name, type=Path)
    p.add_argument("--cache-mb", type=int, default=256)
    p.add_argument("--timeout", type=int, default=1200)
    args = p.parse_args()
    if args.timeout < 1 or args.cache_mb < 1:
        p.error("positive timeout and cache required")
    result = compare(args)
    with args.output.open("x") as out:
        print(json.dumps(result, indent=2), file=out)
    if not result["agrees"]:
        raise SystemExit("mismatched cardinalities, see the saved receipt")
