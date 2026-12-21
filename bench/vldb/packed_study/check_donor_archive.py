#!/usr/bin/env python3
"""Audit the linked donor campaigns without a generated graph, executables or network."""
import argparse
import gzip
from itertools import chain
import json
import lzma
from pathlib import Path

from check_comparison import require
import check_donor
import check_pairs
import check_prefixes
import check_runs
from storage import sha256


def files(root, manifest):
    require(manifest["host"] == "Darwin shared host" and manifest["timing_claims"] is False
            and manifest["os_cache"] == "uncontrolled", "wrong evidence class")
    actual = {str(p.relative_to(root)): sha256(p) for p in root.rglob("*")
              if p.is_file() and p != root / "manifest.json"}
    require(actual == manifest["sha256"], "archive changed")
    source, a, shared, end = map(json.loads, (root / "sp2/build.jsonl").read_bytes().splitlines())
    require(source["event"] == "input" and source["release"]["revision"] == manifest["ingestion"]
            and end == {"event": "complete"}, "missing ingestion provenance")
    ledger = {}
    for name, record in (("A", a), ("AS", shared)):
        require(record["cell"] == name and record["match"] is True and record["returncode"] == 0,
                "unverified build")
        ledger[name] = {k: dict(sha256=v["sha256"], size=v["bytes"])
                        for k, v in record["files"].items()}
    return ledger, source["triples"]


def synthetic(root, manifest, save):
    setups = {}
    for name, verifier in (("carry", check_donor), ("runs", check_runs)):
        trial = root / name
        setup = setups[name] = json.loads((trial / "setup.json").read_bytes())
        reader = "carry_reader" if name == "carry" else "run_reader"
        require(setup["commits"] == {"main": manifest["control"], "candidate": manifest[reader]}
                and setup["system"] == "Darwin" and not setup["evict"], "wrong synthetic reader")
        report = verifier.verify(trial)
        save(name, report)
        require(not report["diagnostics"]["changed_demand"], "changed logical work")
    require(setups["carry"]["boot"] == setups["runs"]["boot"] and
            setups["carry"]["binaries"]["main"] == setups["runs"]["binaries"]["main"],
            "changed control")
    return setups["runs"]


def verify(root, details=None):
    manifest = json.loads((root / "manifest.json").read_bytes())
    inventory, triples = files(root, manifest)
    if details:
        details.mkdir()
    summary = {}

    def save(label, report):
        if details:
            (details / (label + ".json")).write_text(json.dumps(report, indent=2, sort_keys=True)+"\n")
        if "diagnostics" in report:
            stats = dict(calls=report["completed"], probes=report["diagnostics"]["probes"])
        elif "prefix_model" in report:
            stats = dict(probes=report["queries"], model=report["prefix_model"])
        else:
            stats = {k: report[k] for k in ("calls", "probes", "activated", "zero")}
        summary[label] = stats

    setup = synthetic(root, manifest, save)
    expected = setup["binaries"]["candidate"]
    pairs = None
    for name in ("prefixes", "pairs-v1", "pairs-v2", "pairs-v3"):
        with lzma.open(root / f"sp2/{name}.jsonl.xz", "rt") as data:
            rows = map(json.loads, data)
            header = next(rows)
            require(header["boot"] == setup["boot"] and header["files"] == inventory and
                    header["revision"] == manifest["run_reader"] and header["triples"] == triples,
                    "SP2 fixture or reader changed")
            if name == "prefixes":
                expected = dict(expected, **{"packed-donors": header["binary_sha256"]})
                report = check_prefixes.verify(chain([header], rows))
            else:
                pairs = pairs or header["cases"]
                require(header["cases"] == pairs and header["binaries"] == expected,
                        "SP2 pair or executable changed")
                report = check_pairs.verify(chain([header], rows))
                require(not report["changed"] and not report["other_reads"], "changed physical demand")
            save(name, report)
    for name, n in (("ids", 32), ("both", 64)):
        with gzip.open(root / f"checks/smoke-{name}.jsonl.gz", "rt") as source:
            calls = [row for row in map(json.loads, source) if "status" in row]
        require(len(calls) == n and all(r["status"] == "ok" for r in calls), "missing smoke tests")
    failures = list(map(json.loads, (root / "checks/failures.jsonl").read_bytes().splitlines()))
    require(len(failures) == 6 and all(row["diagnostic"] and row["action"] for row in failures),
            "incomplete failure record")
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--details", type=Path, help="fresh output directory for full per-query reports")
    args = parser.parse_args()
    print(json.dumps(verify(args.root, args.details), indent=2, sort_keys=True))
