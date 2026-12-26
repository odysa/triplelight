"""Pack or replay authenticated WDBench process-temperature series offline."""

import argparse
from collections import Counter
import gzip
import json
import math
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import paired_cases
import paired_thermal as thermal
from . import gap_provenance as graph, paired_thermal_case
from audit_pack import encoded, parse, require, same, sha, uint
from owned_audit import lines
from owned_protocol import CGROUP
from prepare import digest, manifest
import run

LEDGERS = {"series": "series.jsonl", "samples": "samples.jsonl", "workers": "cgroups.jsonl"}
SUBSET = {
    *graph.SCHEDULE, "format", "panel", "full_manifest_sha256", "case_list_sha256", "phase",
    "requested_anchor", "crj_disjoint", "repeats", "startup_timeout_s", "reference_sha256",
}


def controls(receipt):
    panel = receipt["panel"]
    require(
        panel in thermal.PANELS and receipt["format"] == thermal.FORMAT and receipt["phase"] == "timing"
        and receipt["full_manifest_sha256"] == paired_cases.FULL
        and receipt["case_list_sha256"] == paired_cases.PINS[panel],
        "panel identity",
    )
    source = manifest([], "subset")
    source["query_sha256"] = receipt["query_sha256"]
    require(same(source, {k: receipt[k] for k in graph.SCHEDULE}), "source schedule")
    paired_cases.validate(panel, source["query_sha256"])
    paired_cases.check_reference(receipt)
    require(
        receipt["requested_anchor"] == receipt.get("crj_anchor", "baseline")
        and ("crj_disjoint" not in receipt or receipt["crj_disjoint"] in thermal.DISJOINT)
        and ("crj" not in receipt or receipt["crj"] in thermal.subset.CRJ)
        and receipt.get("dispatch_log", False) is False and not graph.OPTIONS.keys() & receipt.keys(),
        "diagnostic or unknown controls",
    )
    seconds = receipt["startup_timeout_s"]
    require(
        type(seconds) in (int, float) and math.isfinite(seconds) and seconds > 0
        and uint(receipt["repeats"], 1) and sha(receipt["boot_sha256"])
        and same(receipt["cgroup_v2"], CGROUP)
        and ("blank_node_check" not in receipt or receipt["blank_node_check"] == run.ISOLATED_BNODES),
        "startup, repeats, cgroup or blank protocol",
    )
    # Reuse only the graph/control checks on the pinned parent corpus.
    # The entire schedule for this experiment is the validated subset above.
    base = {k: v for k, v in receipt.items() if k not in SUBSET}
    require("query_manifest_sha256" not in base, "unexpected full-run manifest")
    graph.check_controls(dict(base, query_manifest_sha256=paired_cases.FULL))


def provenance(report):
    require(report.keys() == {"receipt", "end", "provenance", "source_revision", *LEDGERS}, "unknown pack fields")
    receipt = report["receipt"]
    controls(receipt)
    graph.bind_store(report["provenance"], receipt)
    require(re.fullmatch("[a-f0-9]{40}", report["source_revision"]), "worker revision")
    end = report["end"]
    require(end.keys() == {"timestamp", "inputs_sha256"}
            and re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", end["timestamp"], re.ASCII), "end receipt")
    hashes = {"receipt.json": digest(encoded(receipt))}
    for field, name in LEDGERS.items():
        require(isinstance(report[field], list), "ledger")
        hashes[name] = digest(lines(report[field]))
    require(end["inputs_sha256"] == hashes, "changed campaign file")
    return graph.reference_data(receipt.get("blank_node_check"), receipt["reference_sha256"])


def summarize(cases):
    slots = [slot for case in cases for slot in case["attempts"]]
    return dict(
        planned=len(slots), attempted=sum(row["window"] != "blocked" for row in slots),
        worker_outcomes=Counter(case["worker_outcome"] for case in cases),
        observed_cold=sum(row["observed_cold"] for row in cases),
        residual_cases=[row["case"] for row in cases if not row["observed_cold"]],
        windows=Counter(row["window"] for row in slots), statuses=Counter(row["status"] for row in slots),
        reference=Counter(row["reference"] for row in slots if "reference" in row),
        vs_initial=Counter(row["same_as_initial"] for row in slots if row.get("same_as_initial")),
        cases=cases,
    )


def consistency(keys, entries):
    """Group all complete answers by case, even if the initial or aligned call failed."""
    groups = {key: {} for key in keys}
    for entry in entries:
        if "sample" in entry and (answer := paired_thermal_case.answer(entry["sample"])) is not None:
            slots = groups[entry["case"]].setdefault(answer, [])
            slots.append(dict(mode=entry["mode"], repeat=entry["repeat"]))
    counts = Counter(sum(map(len, variants.values())) for variants in groups.values())
    conflicts = {key: list(variants.values()) for key, variants in groups.items() if len(variants) > 1}
    comparable = len(groups) - counts[0] - counts[1]
    return dict(assigned=len(groups), no_complete=counts[0], one_complete=counts[1],
                comparable=comparable, consistent=comparable - len(conflicts), conflicts=conflicts)


def replay(report, reference=None):
    config = report["receipt"]
    bags, _, blanks = provenance(report)
    keys = config["query_sha256"]
    if reference:
        checked = config.copy()
        answers = run.reference(reference, checked)
        require(same(config, checked) and same(answers, {k: bags[k] for k in keys if k in bags}),
                "different reference file")
    count = len(config["binaries"]) * len(keys)
    width = 1 + config["repeats"]
    require(len(report["series"]) == len(report["workers"]) == count
            and len(report["samples"]) == count * width, "incomplete launch or slot inventory")
    inventory, previous, index = None, 0, 0
    modes = {}
    for mode in config["binaries"]:
        cases = []
        for start, case in enumerate(keys, 1):
            series = report["series"][index]
            samples = report["samples"][index * width:(index + 1) * width]
            identity = dict(mode=mode, case=case, start=start)
            inventory, details = paired_thermal_case.check(
                config, identity, series, samples, report["workers"][index], previous, inventory,
                bags.get(case), blanks.get(case, 0),
            )
            cases.append(details)
            previous = series["after"]["end_ns"]
            index += 1
        modes[mode] = summarize(cases)
    cross = Counter()
    if len(modes) == 2:
        split = len(keys) * width
        for left, right in zip(report["samples"][:split], report["samples"][split:], strict=True):
            label = (paired_thermal_case.agreement(left["sample"], right["sample"])
                     if "sample" in left and "sample" in right else "blocked")
            cross[label] += 1
    return dict(
        panel=config["panel"], suite=config["suite"], repeats=config["repeats"],
        receipt_sha256=report["end"]["inputs_sha256"]["receipt.json"],
        source_revision=report["source_revision"], modes=modes, cross_mode=cross,
        reference_cases=sum(key in bags for key in keys), consistency=consistency(keys, report["samples"]),
    )


def collect(root, evidence):
    def read(name):
        raw = (root / name).read_bytes()
        value = parse(raw)
        require(raw == encoded(value), "noncanonical metadata")
        return value

    report = dict(
        receipt=read("receipt.json"), end=read("end.json"), provenance=graph.evidence(evidence),
        source_revision=graph.revision(evidence / "worker.sha"),
    )
    for key, name in LEDGERS.items():
        raw = (root / name).read_bytes()
        report[key] = [parse(line) for line in raw.splitlines()]
        require(raw == lines(report[key]), "noncanonical or truncated ledger")
    return report


def check(raw, expected=None):
    require(expected is None or digest(raw) == expected, "wrong archive SHA-256")
    data = gzip.decompress(raw)
    report = parse(data)
    require(encoded(report) == data, "noncanonical archive")
    return replay(report)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    pack = actions.add_parser("pack")
    pack.add_argument("root", type=Path)
    pack.add_argument("--reference", type=Path, required=True)
    pack.add_argument("--evidence", type=Path, required=True)
    audit = actions.add_parser("audit")
    audit.add_argument("--sha256")
    for action in (pack, audit):
        action.add_argument("archive", type=Path)
        action.add_argument("--summary", type=Path)
    args = parser.parse_args(argv)
    if args.action == "pack":
        report = collect(args.root, args.evidence)
        result = replay(report, args.reference)
        raw = gzip.compress(encoded(report), mtime=0)
        with args.archive.open("xb") as out:
            out.write(raw)
    else:
        raw = args.archive.read_bytes()
        result = check(raw, args.sha256)
    result["sha256"] = digest(raw)
    if args.summary:
        with args.summary.open("xb") as out:
            out.write(encoded(result))
        for mode in result["modes"].values():
            del mode["cases"]
    print(json.dumps(result, sort_keys=True))
    mismatched = any(mode["reference"]["mismatch"] for mode in result["modes"].values())
    return int(mismatched or bool(result["consistency"]["conflicts"]))


if __name__ == "__main__":
    raise SystemExit(main())
