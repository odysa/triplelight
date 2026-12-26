"""Pack or replay one expanded P gate/full run. Keep W1 archives and their pins separate."""

import argparse
from datetime import datetime
import gzip
import json
from pathlib import Path
import sys

from . import expanded_run as runner, gap_attempts, gap_cache, gap_pack, gap_provenance
from audit_pack import STORE, SUPPORT, encoded, ordered, parse, require, same, sha
from owned_audit import lines
from prepare import digest
import run


FORMAT = "wdbench-expanded-pack-v1"
BASELINE = Path(__file__).resolve().parents[2] / "results/wd-linux-import-01/baseline.json.gz"
FIELDS = {
    "format", "receipt_sha256", "config", "provenance", "samples_sha256", "samples",
    "cgroups_sha256", "workers", "coverage_sha256", "residency",
}


# Source tree 2fe693511. Only archived receipts may use its exact
# commitment. Fresh runs and raw packing must identify the current tree.
W4_COLLECTOR = "cc91d7340ccad7c86b2ac8728429a996798c97cde4f3b1208e57b659ae22b7e1"


def settings(config, pin):
    mode, = config["binaries"]
    suite = config["suite"]
    require(pin == W4_COLLECTOR or pin == runner.collector(), "unknown collector")
    fixed = runner.parameters(mode, suite, config["requested"], pin)
    require(fixed["query_manifest_sha256"] == SUPPORT[suite + "_manifest_sha256"], "schedule registration")
    require(fixed["manifest_sha256"] == STORE, "store registration")
    require(all(same(fixed[k], v) for k, v in gap_provenance.FIXED.items()), "graph registration")
    stamp = config["timestamp"]
    clock = "%Y-%m-%dT%H:%M:%SZ"
    require(datetime.strptime(stamp, clock).strftime(clock) == stamp, "timestamp")
    fixed["timestamp"] = stamp
    for key in ("boot_sha256", "residency_boot_sha256", "kernel_sha256"):
        require(sha(config[key]), "system commitment")
        fixed[key] = config[key]
    require(same(fixed, config), "modified controls or worker")
    return mode


def review(config, rows, workers, bags, counts, blanks):
    """A gate is a ranked subsequence of full. Only an uninterrupted prefix can be partial."""
    selected = ordered(config["suite"])
    keys = [case.key for case in selected]
    require([row["case"] for row in rows] == keys[:len(rows)], "incorrect assignment prefix")
    bags = {key: bags[key] for key in keys if key in bags}
    _, modes = gap_attempts.records(config, rows, bags)
    workers_ok = gap_attempts.workers(config, modes, workers)
    mode, = modes
    scores = gap_attempts.summary(modes[mode], selected, bags, counts, blanks)
    issues = [k for k in ("missing", "typed_wrong", "invalid_answer", "count_disputes", "blank_conflicts")
              if scores[k]]
    if not workers_ok:
        issues.append("cgroups")
    coverage = digest(encoded(run.coverage(selected, modes)))
    return dict(mode=mode, suite=config["suite"], scores=scores, issues=issues), coverage


def bind_import(proof, config):
    """The unchanged W1 store and importer are already committed independently of these timings."""
    raw = BASELINE.read_bytes()
    require(digest(raw) == config["import_sha256"], "Linux import commitment")
    source = parse(gzip.decompress(raw))["arms"]["baseline"]
    gap_provenance.bind_store(proof, config)
    require(all(proof[k] == source[k] for k in ("store", "manifest_hex", "importer_revision")),
            "different import or store inventory")
    require(all(proof[k + "_sha256"] == source[k]["log_sha256"] for k in ("build", "verify")),
            "different import logs")
    importer = "triplelight-import-hdt"
    require(proof["binaries"][importer] == source["binaries"][importer], "different importer")
    require(all(proof["binaries"][name] == runner.BINARIES[mode]
                for mode, name in gap_provenance.WORKERS.items()), "different P workers")
    return source["verified_bytes"]


def replay(report, pin):
    require(report.keys() == FIELDS and report["format"] == FORMAT, "unexpected pack")
    config, proof = report["config"], report["provenance"]
    settings(config, pin)
    require(report["receipt_sha256"] == digest(encoded(config)), "receipt commitment")
    sizes = bind_import(proof, config)
    rows, workers = report["samples"], report["workers"]
    require(isinstance(rows, list) and report["samples_sha256"] == digest(lines(rows)), "sample commitment")
    require(workers is None or isinstance(workers, list), "worker ledger")
    require(report["cgroups_sha256"] == (None if workers is None else digest(lines(workers))), "worker commitment")
    reference = gap_provenance.reference_data(config["blank_node_check"], config["reference_sha256"])
    result, coverage = review(config, rows, workers, *reference)
    issues = result["issues"]
    if report["coverage_sha256"] is None:
        issues.append("coverage")
    else:
        require(report["coverage_sha256"] == coverage, "incorrect coverage")
    if report["residency"] is None:
        issues.append("missing_residency")
    else:
        cache = gap_cache.replay(report)
        before = report["residency"]["before"]
        require(before["boot"] == config["residency_boot_sha256"], "residency boot")
        require({name: f["bytes"] for name, f in before["files"].items()} == sizes, "different store sizes")
        result["residency"] = cache
        if cache["exit_code"]:
            issues.append("exit_code")
        if cache["requested_cold"] and not cache["observed_cold"]:
            issues.append("residual_pages")
    return result


def observations(root, config):
    paths = [root.with_name(root.name + suffix) for suffix in (".before.json", ".after.json", ".status")]
    if not any(p.exists() for p in paths):
        return None
    require(all(p.is_file() for p in paths), "incomplete residency sidecars")
    result = {"boot_sha256": config["boot_sha256"], "exit_code": parse(paths[2].read_bytes())}
    for key, path in zip(("before", "after"), paths[:2], strict=True):
        raw = path.read_bytes()
        result[key] = parse(raw)
        require(raw == (json.dumps(result[key], sort_keys=True, indent=2) + "\n").encode(), "residency encoding")
    return result


def collect(root, evidence, pin):
    require(pin == runner.collector(), "collector source mismatch")
    require({p.name for p in root.iterdir()} <= {"receipt.json", "samples.jsonl", "cgroups.jsonl", "coverage.json"},
            "unexpected diagnostics or mixed run directory")
    raw = (root / "receipt.json").read_bytes()
    config = parse(raw)
    require(raw == encoded(config), "noncanonical receipt")
    require(gap_provenance.revision(evidence / "worker.sha") == runner.P_REVISION, "worker revision")
    samples_hash, rows = gap_pack.ledger(root / "samples.jsonl")
    workers_hash, workers = gap_pack.ledger(root / "cgroups.jsonl")
    coverage = root / "coverage.json"
    report = dict(
        format=FORMAT, config=config, receipt_sha256=digest(raw), provenance=gap_provenance.evidence(evidence),
        samples_sha256=samples_hash, samples=rows, cgroups_sha256=workers_hash, workers=workers,
        coverage_sha256=digest(coverage.read_bytes()) if coverage.is_file() else None,
        residency=observations(root, config),
    )
    report["summary"] = replay(report, pin)
    return report


def check(raw, pin, expected):
    require(digest(raw) == expected, "archive commitment")
    payload = gzip.decompress(raw)
    report = parse(payload)
    require(encoded(report) == payload, "noncanonical archive")
    summary = report.pop("summary")
    require(same(replay(report, pin), summary), "incorrect summary")
    return summary


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("paths", type=Path, nargs="+")
    parser.add_argument("--collector-sha256", required=True)
    parser.add_argument("--evidence", type=Path)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--sha256")
    args = parser.parse_args(argv)
    pin = args.collector_sha256
    if args.check:
        if len(args.paths) != 1 or args.evidence or not sha(args.sha256):
            parser.error("use --check ARCHIVE --sha256 PIN")
        raw = args.paths[0].read_bytes()
        summary = check(raw, pin, args.sha256)
    else:
        if len(args.paths) != 2 or not args.evidence or args.sha256:
            parser.error("use RUN ARCHIVE --evidence DIRECTORY")
        root, output = args.paths
        report = collect(root, args.evidence, pin)
        raw = gzip.compress(encoded(report), mtime=0)
        summary = report["summary"]
        with output.open("xb") as stream:
            stream.write(raw)
    print(json.dumps(dict(sha256=digest(raw), summary=summary), sort_keys=True))
    return int(bool(summary["issues"]))


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, EOFError, KeyError, TypeError, ValueError) as error:
        print(f"Invalid expanded evidence ({error})", file=sys.stderr)
        sys.exit(2)
