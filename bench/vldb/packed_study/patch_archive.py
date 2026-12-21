#!/usr/bin/env python3
"""Compact or replay all seven graph/layout cells with exact source and arm linkage."""
import argparse
import gzip
from itertools import chain
import json
import lzma
from pathlib import Path
import re
from uuid import UUID, uuid4

from check_comparison import require
from check_donor_archive import files
from check_patch import verify as panel
from package_boundaries import check, digest, encoded
from patch_graphs import DATA, FLAGS, INGEST, OPTIONS
from patch_panels import GRAPHS
import patch_oracle

VERSION = "packed-exception-ranks-darwin-v1"
MODES = ("prefixes", "pairs")


def controls(root, manifest):
    sp2, size = files(root, manifest)
    original = json.loads((root / "sp2/build.jsonl").read_bytes().splitlines()[0])
    binary = original["release"]["files"]["triplelight"]
    require(original["sha256"] == "bca8c1206c53fee84dda0ffce13ef1f897ef609ef92dc324abd7f628beadfcb6",
            "wrong development graph")
    stores = {("sp2", name): inventory for name, inventory in sp2.items()}
    records = iter(map(json.loads, (root / "holdouts.jsonl").read_bytes().splitlines()))
    for graph, expected in DATA.items():
        for cell, flags in FLAGS.items():
            row = next(records)
            require((row["label"], row["cell"]) == (graph, cell)
                    and row["input_sha256"] == expected and row["returncode"] == 0
                    and row["binary_sha256"] == binary and row["revision"] == INGEST
                    and row["flags"] == flags and row["options"] == OPTIONS, "unmatched ingestion")
            stores[graph, cell] = row["files"]
    require(next(records, None) is None, "extra ingestion")
    return stores, size


def gates(root, manifest):
    failed = list(map(json.loads, (root / "checks/failures.jsonl").read_bytes().splitlines()))
    require([r["stage"] for r in failed] == manifest["failures"]
            and all(row["diagnostic"] and row["action"] for row in failed), "missing failures")
    with gzip.open(root / "checks/passed.jsonl.gz", "rt") as records:
        passed = {row["stage"].split("-")[-1]: row["proof"] for row in map(json.loads, records)}
    for stage, marker in (("unit", "test result: ok."), ("base", "test result: ok."),
                          ("forced", "test result: ok."), ("clippy", "    Finished "),
                          ("des", "deslop: ok")):
        require(any(line.startswith(marker) for line in passed[stage]), "missing local check")
    require({"packed_patches published=0 reused=1", "packed_patches published=1 reused=0"}
            <= set(passed["unit"]), "missing exercised exception path")


def verify(root, details=None):
    manifest = json.loads((root / "manifest.json").read_bytes())
    require(manifest["version"] == VERSION and manifest["ingestion"] == INGEST
            and all(re.fullmatch("[a-f0-9]{40}", manifest[key])
                    for key in ("preregistered", "run_reader", "protocol", "audit")), "missing source")
    stores, development_size = controls(root, manifest)
    gates(root, manifest)
    if details:
        details.mkdir()
    boot, graph_identity, summary, exceptions = None, {}, {}, {}
    for graph, cell in GRAPHS:
        name = f"{graph}-{cell}"
        cell_stores = {"A": stores[graph, "A"], "AS": stores[graph, cell]}
        item = summary[name] = dict(files={label:sum(v["size"] for v in inventory.values())
                                           for label, inventory in cell_stores.items()})
        for mode in MODES:
            with lzma.open(root / mode / (name + ".jsonl.xz"), "rt") as source:
                rows = map(json.loads, source)
                setup = next(rows)
                boot = boot or UUID(setup["boot"])
                require(UUID(setup["boot"]) == boot and setup["files"] == cell_stores
                        and setup["revision"] == manifest["run_reader"], "changed worker or store")
                source_id = (setup["triples"], setup["pos_rows_sha256"])
                require(graph_identity.setdefault(graph, source_id) == source_id
                        and (graph != "sp2" or setup["triples"] == development_size),
                        "graph identity changed")
                if mode == "prefixes":
                    require(setup["binary_sha256"] == manifest["binaries"]["packed-donors"],
                            "wrong native reader")
                    degrees = [c["rows"] for c in setup["cases"] if c["pair"]]
                else:
                    require(setup["degrees"] == degrees and setup["binaries"] == manifest["binaries"],
                            "changed pair population or binaries")
                report = panel(chain([setup], rows), mode, graph, cell)
            if mode == "prefixes" and graph == "sp2":
                receipt = json.loads((root / "sp2/chains.json").read_bytes())
                require(receipt["files"] == cell_stores["AS"], "wrong chain capsule")
                bounds = patch_oracle.development(receipt, report)
                if details:
                    (details / "capacity.json").write_bytes(encoded(bounds))
                item["oracle"] = dict(patch_oracle.exhaustive(), saturation=bounds["saturation"],
                                      bytes=[bounds["optimum"][i] for i in (0, 64, -1)])
            if details:
                (details / f"{name}-{mode}.json").write_bytes(encoded(report))
            item[mode] = {k:v for k, v in report.items() if k not in ("totals", "comparisons")}
            for tag, record in report["comparisons"].items():
                if record["changed"] or record["outside"]:
                    exceptions[f"{name}/{tag}"] = dict(changed=record["changed"], outside=record["outside"])
    require(exceptions == manifest["exceptions"], "changed demand or unrelated I/O")
    return summary


def package(args):
    root = args.root
    root.mkdir()
    for sub in (*MODES, "sp2", "checks"):
        (root/sub).mkdir()
    (root / "sp2/build.jsonl").write_bytes(check(args.development.read_bytes()))
    (root / "sp2/chains.json").write_bytes(check(args.chains.read_bytes()))
    (root / "holdouts.jsonl").write_bytes(check(args.holdouts.read_bytes()))
    failed, passed = check(args.failures.read_bytes()), check(args.passed.read_bytes())
    (root / "checks/failures.jsonl").write_bytes(failed)
    (root / "checks/passed.jsonl.gz").write_bytes(gzip.compress(passed, mtime=0))
    boot, alias = None, str(uuid4())
    for graph, cell in GRAPHS:
        name = f"{graph}-{cell}.jsonl"
        for mode in MODES:
            path = getattr(args, mode) / (name + ".gz")
            with gzip.open(path, "rb") as data, lzma.open(root / mode / (name + ".xz"), "xb", preset=5) as out:
                header = json.loads(data.readline())
                boot = boot or UUID(header["boot"])
                require(UUID(header["boot"]) == boot and header.pop("graph") == graph,
                        "changed boot or unexpected graph label")
                header["boot"] = alias
                check(encoded(header))
                out.write((json.dumps(dict(header, graph=graph), separators=(",", ":")) + "\n").encode())
                for line in data:
                    out.write(check(line))
    manifest = dict(
        version=VERSION, host="Darwin shared host", timing_claims=False, os_cache="uncontrolled",
        boot_policy="pseudonymous common UUID", ingestion=INGEST, preregistered=args.preregistered,
        run_reader=header["revision"], protocol=args.protocol, audit=args.audit, binaries=header["binaries"],
        failures=[json.loads(line)["stage"] for line in failed.splitlines()],
        exceptions=json.loads(check(args.exceptions.read_bytes())) if args.exceptions else {},
        sha256={str(path.relative_to(root)):digest(path.read_bytes()) for path in root.rglob("*")
                if path.is_file()})
    (root / "manifest.json").write_bytes(encoded(manifest))
    return verify(root)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(required=True)
    view = actions.add_parser("check")
    view.add_argument("root", type=Path)
    view.add_argument("--details", type=Path)
    view.set_defaults(run=lambda args: verify(args.root, args.details))
    pack = actions.add_parser("package")
    for name in ("development", "chains", "holdouts", *MODES, "failures", "passed", "root"):
        pack.add_argument(name, type=Path)
    for name in ("preregistered", "protocol", "audit"):
        pack.add_argument("--"+name, required=True)
    pack.add_argument("--exceptions", type=Path)
    pack.set_defaults(run=package)
    options = parser.parse_args()
    print(json.dumps(options.run(options), indent=2, sort_keys=True))
