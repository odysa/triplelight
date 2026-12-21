#!/usr/bin/env python3
"""Replay four bounded, derived scalar probes. Timings are shared-host diagnostics."""
import argparse
from collections import Counter
import json
from pathlib import Path
import re
import sys

from frame_probe import IDS, REFERENCE, TRIPLES, cases, digest, query, typed_count
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from frame_metrics import check_work, compare, require

QUERY = {
    "c2rpqs/124": "c6586337cc779f1ee3ed2cf1480aab13b8b2eebad01a7bf23b606d78f920b187",
    "c2rpqs/127": "9999ceba8adb86df7413ac49dfab177975bac17def915755a839cd216aa7b5d8",
    "c2rpqs/234": "5b45c5f8bccd713e730ad1cb3ae5eb5e968f2b9ac02097b6372fd97101643c3f",
    "c2rpqs/143": "ea462f465dfd6be277af9f8111c25bb9c0043f2570b715616133b52fac3105fa",
}


def audit(paths, source=None):
    raw = REFERENCE.read_bytes()
    expected = json.loads(raw)
    headers = {k: expected[k] for k in ("source_commit", "source_sha256", "dataset", "graph_variant",
                                       "mapping_sha256", "expected_triples")}
    headers.update(source_hdt_sha256=expected["hdt_sha256"], reference_sha256=digest(raw),
                   query_sha256={k: expected["query_sha256"][k] for k in IDS}, suite="frame-scalar-v1",
                   threads=1, memory_mib=1024, cache_mib=128, mode="ids", strategy="meeting")
    require(headers["expected_triples"] == TRIPLES and tuple(QUERY) == IDS, "wrong graph or cases")
    if source:
        pool = {c.key: c for c in cases(source, "full")}
        require(all(digest(pool[k].query) == headers["query_sha256"][k]
                    and digest(query(pool[k])) == QUERY[k] for k in IDS), "changed source")
    identity = {}
    controls, order, statuses, checked = {}, {}, Counter(), Counter()
    for path in paths:
        rows = [json.loads(line) for line in path.read_bytes().splitlines()]
        h = rows.pop(0)
        require(all(h[k] == v for k, v in headers.items()), "wrong graph, limits or reference")
        require(type(h["ordered"]) is bool and type(h["repeat"]) is int and 1 <= h["repeat"] <= 4,
                "invalid repeat or ordering setting")
        require(re.fullmatch("[0-9a-f]{64}", h["binary_sha256"]) and re.fullmatch("[0-9a-f]{64}", h["store_sha256"]),
                "missing store or binary provenance")
        require(all(identity.setdefault(k, h[k]) == h[k] for k in ("kernel", "arch", "store_sha256")),
                "mixed hosts or stores")
        require([(r["id"], r["repeat"]) for r in rows] == [(k, i) for k in IDS for i in range(h["repeat"])],
                "missing or reordered attempt")
        for r in rows:
            key = r["id"]
            require(r["query_sha256"] == QUERY[key], "changed scalar")
            statuses[r["status"]] += 1
            if r["status"] != "ok":
                require(r["status"] not in ("mismatch", "invalid_answer"), "incorrect result")
                continue
            require(r["agrees"] is True and r["id_rows"] == 1
                    and r["typed"] == typed_count(expected["answers"][key][0]), "wrong scalar")
            require(len(r["demand"]) == 1, "ambiguous dispatch")
            d = r["demand"][0]
            check_work(d, h["policy"], ordered=h["ordered"], frontier=h.get("frontier", "hash"))
            # Earlier captures use a pre-instrumentation worker. Frontier
            # occupancy needs an ordered control from the matching binary.
            if "frontier" in d:
                target = key, h["binary_sha256"]
                if h["policy"] == "control":
                    controls.setdefault(target, d)
            else:
                target = key
                if h["policy"] == "off":
                    controls.setdefault(target, d)
            require(target in controls, "missing historical control")
            compare(controls[target], d, h["policy"])
            if h["ordered"]:
                require(order.setdefault(key, d["demand_sha256"]) == d["demand_sha256"], "changed order")
                checked[key] += 1
    return dict(statuses=statuses, verified_orders=checked, counts={k: expected["answers"][k][0] for k in IDS})


def bundle(root, source=None):
    manifest = json.loads((root / "manifest.json").read_bytes())
    files = manifest["files"]
    require(list(root.glob("*.jsonl")) and set(files) == {p.name for p in root.glob("*.jsonl")},
            "missing or additional receipt")
    for name, spec in files.items():
        raw = (root / name).read_bytes()
        require(spec["sha256"] == digest(raw), "changed receipt")
        h = json.loads(raw.splitlines()[0])
        require((h["policy"], h.get("frontier"), h["ordered"], h["binary_sha256"])
                == (spec["policy"], spec.get("frontier"), spec["ordered"],
                    manifest["builds"][spec["build"]]["binary_sha256"]),
                "changed worker or policy")
    return audit([root / name for name in files], source)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--source", type=Path)
    args = parser.parse_args()
    print(json.dumps(bundle(args.root, args.source), indent=2))
