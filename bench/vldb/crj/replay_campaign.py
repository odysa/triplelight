#!/usr/bin/env python3
"""Reconstruct paired synthetic receipts and check every typed bag against its fixture."""
import argparse
from collections import Counter, defaultdict
import gzip
import json
from pathlib import Path
from statistics import median
import sys
from tempfile import TemporaryDirectory

from check_trials import inspect, summarize
import frame_metrics
from open_metrics import check_sample
from trials import DOMAINS, checksum, require

WORKLOADS = Path(__file__).resolve().parent / "workloads"
sys.path.insert(0, str(WORKLOADS))
import generate
from workloads import bridges, closed_counts, closed_walks, domains, open_counts, products, returns, supports


def unpack(root, destination):
    """Only inflate known trial members. The receipt hashes the original bytes."""
    destination.mkdir()
    for name in ("manifest.json", "complete.json"):
        (destination / name).write_bytes((root / name).read_bytes())
    for name in json.loads((destination / "complete.json").read_bytes())["digests"]:
        if name == "manifest.json":
            continue
        require(Path(name).name == name and name.endswith(".jsonl"), "invalid trial member")
        member = root / name
        packed = root / (name + ".gz")
        require(member.is_file() != packed.is_file(), "ambiguous or absent trial member")
        data = member.read_bytes() if member.is_file() else gzip.decompress(packed.read_bytes())
        (destination / name).write_bytes(data)


def fixture(folder, spec):
    if spec["split"] == "open-counts":
        open_counts.generate(folder, spec["sizes"], spec["fanout"], spec["families"], spec["directions"])
    elif spec["split"] == "domains":
        domains.generate(folder, spec["sizes"], spec["families"])
    elif spec["split"] == "closed-counts":
        closed_counts.generate(folder, spec["sizes"], spec["links"], spec["families"])
    elif spec["split"] == "bridges":
        bridges.generate(folder, spec["sizes"])
    elif spec["split"] == "closed":
        closed_walks.generate(folder, spec["sizes"])
    elif spec["split"] == "supports":
        supports.generate(folder, spec["sizes"])
    elif spec["split"] == "returns":
        returns.generate(folder, spec["sizes"])
    elif "families" in spec:
        products.generate(folder, spec["sizes"], spec["families"])
    elif spec["split"] in ("rectangle", "postings", "tails", "tradeoff", "residuals", "assistance", "spokes", "dependencies", "fans", "frames", "frontiers"):
        generate.generate(folder, spec["split"], generate.SIZES[spec["split"]])
    else:
        registered = json.loads((WORKLOADS / "registration.json").read_bytes())["splits"][spec["split"]]
        generate.generate(folder, spec["split"], registered["sizes"])
        require(checksum(folder / "manifest.json") == registered["manifest_sha256"], "fixture drift")
    return json.loads((folder / "manifest.json").read_bytes())


def check_fixture(run, rows, reference, digest):
    require(run["dataset"]["workload_sha256"] == digest
            and run["dataset"]["graph_sha256"] == reference["graph_sha256"]
            and run["expected_triples"] == reference["triples"], "wrong fixture")
    cases = {c["id"]: c for c in reference["cases"]}
    require(list(run["query_sha256"].items()) == [(k, v["query_sha256"]) for k, v in cases.items()],
            "wrong request or case order")
    if reference["split"] in ("frames", "frontiers") and run["diagnostics"]:
        frame_metrics.check_fixture(run, rows)
    for samples in rows.values():
        for sample in samples:
            if reference["split"] == "open-counts":
                check_sample(sample, cases[sample["id"]], run)
            for result in sample.get("closed_stats", []):
                case = cases[sample["id"]]
                if not result["fallback"] and "multiplicity" in result:
                    require(result["multiplicity"] == case["expected_count"], "wrong closed-walk count")
            for result in sample.get("domain_stats", []):
                case = cases[sample["id"]]
                if result["complete"]:
                    require(result["width"] == case["width"] and result["rows"] == case["demands"],
                            "wrong endpoint domain")
                    require(result["emitted"] == case["typed"][0], "changed multiplicity")
                    require(result["strategy"] in DOMAINS, "unknown endpoint strategy")
                    pivots = case["demands"] if result["strategy"] == "scalar" else case["pairs"]
                    require(result["pivots"] == pivots, "wrong demand count")
            for result in sample.get("factor_stats", []):
                case = cases[sample["id"]]
                require(result["count"] == case["expected_count"], "wrong factor count")
                require(0 <= result["bulk"] <= result["count"], "invalid bulk contribution")
            if sample["status"] == "ok":
                require(sample["typed"] == cases[sample["id"]]["typed"], "independent oracle mismatch")


def by_query(mode, rows):
    # First pool repetitions within a block, then give every block equal weight.
    times = defaultdict(lambda: defaultdict(list))
    outcomes = defaultdict(Counter)
    for sample in rows:
        name = sample["id"]
        outcomes[name][sample["status"]] += 1
        if sample["status"] == "ok" and sample["repeat"] >= 0:
            times[name][sample["block"]].append(sample[mode + "_ns"])
    return {name: (median([median(t) for t in times[name].values()]) / 1e6
                   if set(counts) == {"ok"} else dict(counts))
            for name, counts in outcomes.items()}


def check_logs(root, rows):
    # Joining telemetry by worker verifies the append cursor including empty batches.
    seen = defaultdict(list)
    for samples in rows.values():
        for r in samples:
            seen["events", r["worker"]].extend(r["batches"])
            for name in ("factor", "support", "closed", "bridge", "domain", "open"):
                if name + "_stats" in r:
                    seen[name, r["worker"]].extend(r[name + "_stats"])
    for (name, i), records in seen.items():
        with (root / f"{name}-{i}.jsonl").open("rb") as stream:
            require(records == [json.loads(line) for line in stream], f"{name} attribution drift")


def check_controls(common, name, phase, run):
    groups = {
        None: ("boot_sha256", "kernel", "cache_mib", "stats", "threads", "cgroup_v2"),
        name: ("store", "memory_mib", "max_rows", "max_bytes", "timeout_s", "grace_s"),
        (name, phase): ("schedule", "runs", "warmups"),
    }
    for scope, fields in groups.items():
        for field in fields:
            require(common.setdefault((scope, field), run[field]) == run[field], f"{field} drift")


def review(root, work):
    spec = json.loads((root / "campaign.json").read_bytes())
    require(spec["format"] == "crj-campaign-v1" and spec["fixtures"], "wrong campaign")
    common = {}
    result = {}
    for name, group in spec["fixtures"].items():
        require(Path(name).name == name and name not in ("", "..", "."), "invalid group")
        directory = work / name
        reference = fixture(directory, group)
        require(group["phases"] in (["diagnostic"], ["diagnostic", "timed"]), "missing diagnostics")
        for mode in ("ids", "http"):
            for phase in group["phases"]:
                require(phase in ("diagnostic", "timed"), "invalid phase")
                key = f"{name}-{mode}-{phase}"
                location = work / key
                unpack(root / key, location)
                run, rows = inspect(location)
                check_fixture(run, rows, reference, checksum(directory / "manifest.json"))
                require(run["mode"] == mode and run["diagnostics"] == (phase == "diagnostic"),
                        "wrong mode or phase")
                require(list(rows) == group["arms"], "wrong policy set")
                require(run["boot_sha256"] and run["binaries"] == spec["binaries"][mode], "wrong binaries or boot")
                check_controls(common, name, phase, run)
                summary = summarize(location)
                # libm and Python versions differ in the last bits of geometric means.
                for metrics in summary["arms"].values():
                    if "paired_gm_by_block" in metrics:
                        metrics["paired_gm_by_block"] = [round(v, 8) for v in metrics["paired_gm_by_block"]]
                if run["diagnostics"]:
                    check_logs(location, rows)
                else:
                    summary["query_ms_or_status"] = {arm: by_query(mode, samples) for arm, samples in rows.items()}
                result[key] = summary
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    with TemporaryDirectory() as tmp:
        print(json.dumps(review(parser.parse_args().root, Path(tmp)), indent=2))
