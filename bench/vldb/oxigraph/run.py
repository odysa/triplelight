#!/usr/bin/env python3
"""Measure fully materialized Oxigraph SELECTs using the shared embedded protocol."""
import argparse
import hashlib
import json
from pathlib import Path
import platform
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from modes import run_embedded, sha256
from run_queries import load_queries


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("suite", help=".rq directory or synthetic:bsbm/lubm/watdiv")
    parser.add_argument("store", type=Path, help="existing offline Oxigraph RocksDB directory")
    parser.add_argument("output", type=Path)
    parser.add_argument("--binary", type=Path, default=HERE / "target/release/oxigraph-embedded-bench")
    parser.add_argument("--reference", type=Path, help="check query hashes and answers against modes.py JSON")
    parser.add_argument("--load-info", type=Path, help="engines/measure.py info JSON from loading this Oxigraph store")
    parser.add_argument("--runs", type=int, default=5)
    args = parser.parse_args()
    queries = load_queries(args.suite)
    if not queries or args.runs < 1:
        parser.error("need SELECT queries and a positive number of timed samples")
    store = args.store.resolve()
    if not (store / "CURRENT").is_file():
        parser.error("expected an existing Oxigraph store")
    if args.output.resolve().is_relative_to(store):
        parser.error("keep reports outside the read-only store")
    manifest = (store / "CURRENT").read_text().strip()
    if not manifest.startswith("MANIFEST-") or Path(manifest).name != manifest:
        parser.error("expected a RocksDB manifest in CURRENT")
    query_hashes = {name: hashlib.sha256(text.encode()).hexdigest() for name, text in queries}
    reference = None
    if args.reference:
        if args.output.resolve() == args.reference.resolve():
            parser.error("choose a separate output file for the comparator")
        reference = json.loads(args.reference.read_text())
        if reference["query_sha256"] != query_hashes or reference["queries"].keys() != query_hashes.keys():
            parser.error("reference query set or text differs from this suite")

    binary = args.binary.resolve()
    boot = Path("/proc/sys/kernel/random/boot_id")
    report = dict(
        engine="oxigraph", version="0.5.14", cache="engine default",
        timestamp=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        kernel=platform.release(), boot=boot.read_text().strip() if boot.exists() else None,
        manifest_sha256=sha256(store / manifest), lock_sha256=sha256(HERE / "Cargo.lock"),
        binaries={"O": {binary.name: sha256(binary)}}, query_sha256=query_hashes, queries={},
    )
    if args.load_info:
        info = json.loads(args.load_info.read_text())
        if not report["boot"] or info["boot"] != report["boot"]:
            parser.error("load information does not match this boot")
        if "0.5.14" not in info["version"] or info["queries_sha256"] != query_hashes:
            parser.error("load information does not match this Oxigraph version and suite")
        report.update(dataset=info["dataset"], input_sha256=info["input_sha256"],
                      load_info_sha256=sha256(args.load_info))
    with tempfile.TemporaryDirectory() as work:
        results = run_embedded(binary, store, "owned", queries, args.runs, Path(work), timeout=7200)

    mismatches = {}
    for name, sample in results.items():
        answer = sample.pop("rows_sha256")
        report["queries"][name] = dict(answer=answer, owned={"O": [sample]})
        if reference is not None:
            expected = reference["queries"][name]["answer"]
            if answer != expected:
                mismatches[name] = dict(expected=expected, actual=answer)
    if reference is not None:
        report["reference_sha256"] = sha256(args.reference)
        report["mismatches"] = mismatches
    args.output.write_text(json.dumps(report, indent=2) + "\n")
    if mismatches:
        raise SystemExit("typed answer mismatch for " + ", ".join(mismatches))


if __name__ == "__main__":
    main()
