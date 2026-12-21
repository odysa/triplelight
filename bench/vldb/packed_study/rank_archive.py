#!/usr/bin/env python3
"""Package or verify the linked rank-bound experiments and local test receipts."""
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
import check_pairs
import check_prefixes
from donor_pairs import CERTIFICATES as PAIRS
from donor_prefixes import CERTIFICATES as PREFIXES
from package_boundaries import check, digest, encoded
import rank_theorem

VERSION = "packed-ranks-darwin-v1"


def verify(root, details=None):
    manifest = json.loads((root / "manifest.json").read_bytes())
    require(manifest["version"] == VERSION and
            all(re.fullmatch("[a-f0-9]{40}", manifest[name])
                for name in ("run_reader", "ingestion", "protocol", "audit")), "missing source")
    inventory, triples = files(root, manifest)
    if details:
        details.mkdir()
    summary, common = {}, None
    for name, version in (("prefixes", PREFIXES), ("pairs", PAIRS)):
        with lzma.open(root / f"sp2/{name}.jsonl.xz", "rt") as data:
            rows = map(json.loads, data)
            header = next(rows)
            require(header["version"] == version and header["revision"] == manifest["run_reader"]
                    and header["files"] == inventory and header["triples"] == triples, "wrong build")
            if name == "prefixes":
                common = (UUID(header["boot"]), header["pos_rows_sha256"], header["binary_sha256"])
                degrees = [c["rows"] for c in header["cases"] if c["predicted"]["shared_frames"]]
                report = check_prefixes.verify(chain([header], rows))
                receipt = json.loads((root / "sp2/chains.json").read_bytes())
                require(receipt["files"] == inventory["AS"], "changed chain source")
                bound = rank_theorem.verify(receipt, report["totals"])
                summary["bound"] = dict(rank_theorem.exhaustive(), observed=bound)
                summary[name] = dict(keys=len(header["cases"]), probes=report["queries"],
                                     direct=len(degrees), geometry=report["geometry"])
            else:
                require(header["degrees"] == degrees and common ==
                        (UUID(header["boot"]), header["pos_rows_sha256"], header["binaries"]["packed-donors"]),
                        "wrong worker, graph or pair population")
                report = check_pairs.verify(chain([header], rows))
                summary[name] = {k: report[k] for k in ("queries", "calls", "probes", "zero",
                                                        "activated", "changed", "other_reads")}
                summary[name]["comparisons"] = len(report["checks"])
                require(manifest["exceptions"] == dict(pairs=report["changed"], other=report["other_reads"]),
                        "changed demand or physical exceptions")
            if details:
                (details / (name + ".json")).write_bytes(encoded(report))
    failures = list(map(json.loads, (root / "checks/failures.jsonl").read_bytes().splitlines()))
    require([row["stage"] for row in failures] == manifest["failures"] and
            all(row["diagnostic"] and row["action"] for row in failures), "missing failure record")
    with gzip.open(root / "checks/passed.jsonl.gz", "rt") as source:
        gate = {row["stage"].split("-")[-1]: row["proof"] for row in map(json.loads, source)}
    for stage, marker in (("unit", "test result: ok."), ("base", "test result: ok."),
                          ("forced", "test result: ok."), ("clippy", "    Finished "),
                          ("des", "deslop: ok")):
        require(any(line.startswith(marker) for line in gate[stage]), "missing local check")
    require({"packed_certificate published=0 reused=7", "packed_certificate published=7 reused=0"}
            <= set(gate["unit"]), "missing exercised rank path")
    return summary


def package(args):
    root = args.root
    root.mkdir()
    (root / "checks").mkdir()
    (root / "sp2").mkdir()
    alias, boot = str(uuid4()).encode(), None
    build = check(args.build.read_bytes())
    (root / "sp2/build.jsonl").write_bytes(build)
    (root / "sp2/chains.json").write_bytes(check(args.chains.read_bytes()))
    failed, passed = check(args.failures.read_bytes()), check(args.passed.read_bytes())
    (root / "checks/failures.jsonl").write_bytes(failed)
    (root / "checks/passed.jsonl.gz").write_bytes(gzip.compress(passed, mtime=0))
    for key, path in (("prefixes", args.prefixes), ("pairs", args.pairs)):
        with gzip.open(path, "rb") as raw, lzma.open(root / f"sp2/{key}.jsonl.xz", "xb", preset=5) as out:
            header = raw.readline()
            source = json.loads(header)
            if boot is None:
                boot = source["boot"]
                UUID(boot)
            require(source["boot"] == boot, "host rebooted")
            out.write(check(header.replace(boot.encode(), alias)))
            for line in raw:
                out.write(check(line))
    manifest = dict(
        version=VERSION, host="Darwin shared host", timing_claims=False, os_cache="uncontrolled",
        boot_policy="pseudonymous common UUID", ingestion=json.loads(build.splitlines()[0])["release"]["revision"],
        run_reader=source["revision"], protocol=args.protocol, audit=args.audit,
        failures=[json.loads(line)["stage"] for line in failed.splitlines()],
        exceptions=(json.loads(check(args.exceptions.read_bytes())) if args.exceptions else
                    dict(pairs=[], other=[])),
        sha256={str(p.relative_to(root)): digest(p.read_bytes()) for p in root.rglob("*") if p.is_file()})
    (root / "manifest.json").write_bytes(encoded(manifest))
    return verify(root)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_subparsers(required=True)
    view = action.add_parser("check")
    view.add_argument("root", type=Path)
    view.add_argument("--details", type=Path)
    view.set_defaults(run=lambda args: verify(args.root, args.details))
    pack = action.add_parser("package")
    for name in ("build", "chains", "prefixes", "pairs", "failures", "passed", "root"):
        pack.add_argument(name, type=Path)
    pack.add_argument("--protocol", required=True)
    pack.add_argument("--audit", required=True)
    pack.add_argument("--exceptions", type=Path, help="reviewed paired demand and other reads")
    pack.set_defaults(run=package)
    options = parser.parse_args()
    print(json.dumps(options.run(options), indent=2, sort_keys=True))
