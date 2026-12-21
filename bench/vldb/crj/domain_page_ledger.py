"""Replay local rank-column receipts against HDT and independent synthetic closure."""
import argparse
from collections import Counter
import gzip
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from check_trials import inspect
from domain_pages import verify
from replay_campaign import check_fixture, check_logs, fixture, unpack
from trials import checksum, require
from workloads.domains import FAMILIES


def evidence(root, scratch):
    result, binaries, combined = {}, {}, {}
    synthetic = scratch / "fixture"
    reference = fixture(synthetic, dict(split="domains", families=FAMILIES, sizes=[16, 129, 512]))
    source = checksum(synthetic / "manifest.json")
    for cap in (32, 1):
        for mode in ("ids", "http"):
            name = f"local-{mode}-{cap}"
            private = scratch / name
            unpack(root / name, private)
            meta, rows = inspect(private)
            require(meta["mode"] == mode and meta["threads"] == 1 and meta["diagnostics"]
                    and meta["memory_mib"] == cap and meta["cache_mib"] == 32, "changed diagnostic limits")
            require(list(rows) == ["main", "main-domain-bits", "domain-scalar", "domain-bits",
                                   "domain-span", "domain-byte", "domain-packed"], "policy drift")
            require(binaries.setdefault(mode, meta["binaries"]) == meta["binaries"], "worker drift")
            check_fixture(meta, rows, reference, source)
            check_logs(private, rows)
            details = {(arm, r["id"]): (r["status"], r.get("typed"), r.get("domain_stats"),
                       [{k: v for k, v in b.items() if not k.endswith("_ns")} for b in r["batches"]])
                       for arm, samples in rows.items() for r in samples}
            require(combined.setdefault(cap, details) == details, "interface mismatch")
            failed = [list(key) for key, entry in details.items() if entry[0] != "ok"]
            result[name] = dict(status=Counter(e[0] for e in details.values()), failed=failed,
                                receipt_sha256=checksum(private / "complete.json"))
    # A non-server build stopped when the first candidate process opened.
    # It had already run both baseline workers. Keep the partial receipt
    # outside the complete campaigns and check its prefix independently.
    setup = json.loads((root / "startup-manifest.json").read_bytes())
    rows = {"main": [], "main-domain-bits": []}
    with gzip.open(root / "startup-samples.jsonl.gz") as records:
        for row in map(json.loads, records):
            rows[row["arm"]].append(row)
    require(setup["binaries"]["main"] == binaries["http"]["main"]
            and setup["binaries"]["release"] != binaries["http"]["release"]
            and setup["schedule"][2] == [0, "domain-scalar"], "wrong interrupted panel")
    for arm, group in rows.items():
        require([r["id"] for r in group] == list(setup["query_sha256"])
                and all(r["status"] == "ok" for r in group), "incomplete baseline prefix")
    check_fixture(setup, rows, reference, source)
    startup = root / "startup-diagnostic.txt"
    require("cargo build --release --features server" in startup.read_text(),
            "aborted worker diagnostic drift")
    result["interrupted_http"] = dict(complete_controls=sum(map(len, rows.values())),
                                      startup_failures=1, binary=setup["binaries"]["release"],
                                      diagnostic_sha256=checksum(startup),
                                      samples_sha256=checksum(root / "startup-samples.jsonl.gz"))
    for cap in (128, 16):
        samples = {}
        for mode, prefix in (("ids", "wd"), ("http", "wd-http")):
            name = f"{prefix}-{cap}"
            data = json.loads((root / f"{name}.json").read_bytes())
            require(data["memory_mib"] == cap and data["mode"] == mode
                    and data["binary"] == binaries[mode]["release"], "worker or limit drift")
            result[name] = verify(data)
            samples[mode] = data["rows"]
        require(samples["ids"] == samples["http"], "answer, order, trace or counter drift")
        if cap == 128:
            result["ordered_traces"] = {row["id"]: row["trace_sha256"]
                                        for row in samples["ids"]["bits"]}
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    args = parser.parse_args()
    with TemporaryDirectory() as tmp:
        print(json.dumps(evidence(args.root, Path(tmp)), indent=2))
