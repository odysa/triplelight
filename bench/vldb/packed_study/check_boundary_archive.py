#!/usr/bin/env python3
"""Replay the linked controls, typed results and physical costs of clipped prefix reuse."""
import argparse
import gzip
from itertools import chain
import json
import lzma
from pathlib import Path
import re

from check_comparison import require
from check_donor_archive import files
import check_pairs
import check_prefixes
import check_runs
import donor_theorem
import edge_runs
from donor_pairs import BOUNDARIES as PAIRS
from donor_prefixes import BOUNDARIES as PREFIXES


def verify(root, details=None):
    manifest = json.loads((root / "manifest.json").read_bytes())
    require(manifest["version"] == "packed-boundaries-darwin-v1" and
            all(re.fullmatch("[0-9a-f]{40}", manifest[key])
                for key in ("control", "run_reader", "ingestion", "protocol")), "missing source")
    inventory, triples = files(root, manifest)
    if details:
        details.mkdir()

    def save(label, report):
        if details:
            (details / (label + ".json")).write_text(json.dumps(report, indent=2, sort_keys=True)+"\n")

    setup = json.loads((root / "runs/setup.json").read_bytes())
    require(setup["commits"] == {"main": manifest["control"], "candidate": manifest["run_reader"]}
            and setup["system"] == "Darwin" and not setup["evict"], "wrong synthetic reader")
    runs = check_runs.verify(root / "runs", edge_runs)
    save("runs", runs)
    diag = runs["diagnostics"]
    require(len(diag["physical"])*2 == diag["probes"], "partial physical traces")
    expected = setup["binaries"]["candidate"]
    summary = dict(synthetic=dict(calls=runs["completed"], probes=diag["probes"],
                                  comparisons=len(diag["paired"]), changed=diag["changed_demand"]))
    direct, identity = [], None
    for name, version in (("prefixes", PREFIXES), ("pairs", PAIRS)):
        with lzma.open(root / f"sp2/{name}.jsonl.xz", "rt") as data:
            rows = map(json.loads, data)
            header = next(rows)
            require(header["version"] == version and header["boot"] == setup["boot"]
                    and header["files"] == inventory and header["revision"] == manifest["run_reader"]
                    and header["triples"] == triples, "SP2 fixture or reader changed")
            if name == "prefixes":
                expected = dict(expected, **{"packed-donors": header["binary_sha256"]})
                identity = header["pos_rows_sha256"]
                direct = [c["rows"] for c in header["cases"] if c["predicted"]["shared_frames"]]
                report = check_prefixes.verify(chain([header], rows))
                summary[name] = dict(keys=len(header["cases"]), probes=report["queries"],
                                     direct=len(direct), geometry=report["geometry"])
                receipt = json.loads((root / "sp2/chains.json").read_bytes())
                require(receipt["files"] == inventory["AS"], "different chain source")
                bound = donor_theorem.verify(receipt, report["totals"]["stream/AS-run-edge/0/all"])
                for mode in ("count", "stream"):
                    for cycle in (0, 1):
                        sample = report["totals"][f"{mode}/AS-run-edge/{cycle}/all"]
                        require(donor_theorem.verify(receipt, sample) == bound, "different partition")
                summary["theorem"] = dict(donor_theorem.exhaustive(), observed=bound)
            else:
                require(header["pos_rows_sha256"] == identity and header["degrees"] == direct
                        and header["binaries"] == expected, "changed pair population or executable")
                report = check_pairs.verify(chain([header], rows))
                summary[name] = {k: report[k] for k in ("queries", "calls", "probes", "zero",
                                                        "activated", "changed", "other_reads")}
                summary[name]["comparisons"] = len(report["checks"])
            save(name, report)
    failures = list(map(json.loads, (root / "checks/failures.jsonl").read_bytes().splitlines()))
    require([row["stage"] for row in failures] == manifest["failures"] and
            all(row["diagnostic"] and row["action"] for row in failures), "missing failure records")
    with gzip.open(root / "checks/passed.jsonl.gz", "rt") as source:
        gate = {row["stage"].split("-")[-1]: row["proof"] for row in map(json.loads, source)}
    for stage, marker in (("unit", "test result: ok."), ("base", "test result: ok."),
                          ("forced", "test result: ok."), ("clippy", "    Finished "),
                          ("des", "deslop: ok")):
        require(any(line.startswith(marker) for line in gate[stage]), "missing local check")
    observed = dict(synthetic=diag["changed_demand"], pairs=report["changed"], other=report["other_reads"])
    require(observed == manifest["exceptions"], "changed cost exceptions")
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--details", type=Path, help="fresh output directory for full per-query reports")
    args = parser.parse_args()
    print(json.dumps(verify(args.root, args.details), indent=2, sort_keys=True))
