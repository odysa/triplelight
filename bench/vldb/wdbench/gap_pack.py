"""Publish or replay a full WDBench run with pinned mapped-graph references."""

import argparse
import gzip
import hashlib
import json
from pathlib import Path
import sys

from . import gap_attempts, gap_cache, gap_provenance
from audit_pack import encoded, parse, require, same, sha
from owned_audit import lines
from prepare import digest
import run

FORMAT = "wdbench-gap-run-v1"
RESIDENCY = "wdbench-gap-residency-v1"
FIELDS = {
    "format",
    "source_revision",
    "receipt_sha256",
    "reference_sha256",
    "config",
    "provenance",
    "samples_sha256",
    "coverage_sha256",
    "cgroups_sha256",
    "crj_sha256",
    "samples",
    "workers",
}


def ledger(path):
    if not path.is_file():
        return None, None
    raw = path.read_bytes()
    values = [parse(line) for line in raw.splitlines()]
    require(lines(values) == raw, "noncanonical or truncated runner ledger")
    return digest(raw), values


def dispatch_hash(root, report):
    log, checksums = root / "crj.jsonl", root / "crj-checksums.json"
    if not report["config"].get("dispatch_log"):
        require(not log.exists() and not checksums.exists(), "unexpected diagnostics")
        return None
    if not log.is_file() or not checksums.is_file():
        return None
    checksum = hashlib.sha256()
    with log.open("rb") as stream:
        for raw, sample in zip(stream, report["samples"], strict=True):
            record = parse(raw)
            require(
                raw.endswith(b"\n") and record["id"] == sample["case"] and isinstance(record["batches"], list),
                "wrong diagnostic assignment",
            )
            checksum.update(raw)
    bound = {
        "receipt.json": report["receipt_sha256"],
        "samples.jsonl": report["samples_sha256"],
        "crj.jsonl": checksum.hexdigest(),
    }
    require(parse(checksums.read_bytes()) == bound, "diagnostic checksums")
    return checksum.hexdigest()


def replay(report):
    """Recompute expected bags, per-assignment labels, worker accounting and coverage."""
    fields = FIELDS | {"residency"} if report["format"] == RESIDENCY else FIELDS
    require(report.keys() == fields and report["format"] in (FORMAT, RESIDENCY), "unexpected pack format")
    config = report["config"]
    bags, counts, blanks = gap_provenance.verify(report)
    rows, workers = report["samples"], report["workers"]
    require(
        isinstance(rows, list)
        and ((report["samples_sha256"] is None and not rows) or report["samples_sha256"] == digest(lines(rows))),
        "sample hash",
    )
    require(report["cgroups_sha256"] == (None if workers is None else digest(lines(workers))), "worker hash")
    selected, modes = gap_attempts.records(config, rows, bags)
    workers_ok = gap_attempts.workers(config, modes, workers)
    summary = {m: gap_attempts.summary(r, selected, bags, counts, blanks) for m, r in modes.items()}
    coverage = run.coverage(selected, modes)
    cross = {k.removeprefix("cross_mode."): v for k, v in coverage["all"].items() if k.startswith("cross_mode.")}
    observed = report["coverage_sha256"]
    require(observed is None or sha(observed), "coverage hash")
    coverage_ok = observed == digest(encoded(coverage))
    logged = report["crj_sha256"]
    require(logged is None or (config.get("dispatch_log") and sha(logged)), "dispatch hash")
    diagnostics_ok = bool(config.get("dispatch_log")) == (logged is not None)
    issues = []
    for mode, scores in summary.items():
        for key in ("missing", "typed_wrong", "invalid_answer", "count_disputes", "blank_conflicts"):
            if scores[key]:
                issues.append(f"{mode}.{key}")
    if cross.get("mismatch"):
        issues.append("cross_mode.mismatch")
    if not coverage_ok:
        issues.append("coverage")
    if not workers_ok:
        issues.append("cgroups")
    if not diagnostics_ok:
        issues.append("dispatch")
    result = dict(modes=summary, cross_mode=cross, issues=issues)
    if report["format"] == RESIDENCY:
        cache = gap_cache.replay(report)
        result["residency"] = cache
        if cache["exit_code"]:
            issues.append("exit_code")
        if cache["requested_cold"] and not cache["observed_cold"]:
            issues.append("residual_pages")
    return result


def collect(root, reference, evidence, *, residency=False):
    report = dict(format=FORMAT, **gap_provenance.collect(root, reference, evidence))
    samples_hash, rows = ledger(root / "samples.jsonl")
    workers_hash, workers = ledger(root / "cgroups.jsonl")
    coverage = root / "coverage.json"
    report.update(
        samples_sha256=samples_hash,
        samples=rows or [],
        cgroups_sha256=workers_hash,
        workers=workers,
        coverage_sha256=digest(coverage.read_bytes()) if coverage.is_file() else None,
    )
    report["crj_sha256"] = dispatch_hash(root, report)
    if residency:
        report.update(format=RESIDENCY, residency=gap_cache.collect(root))
    report["summary"] = replay(report)
    return report


def check(raw, expected=None):
    if expected is not None:
        require(digest(raw) == expected, "archive digest")
    pack = parse(gzip.decompress(raw))
    summary = pack.pop("summary")
    require(same(summary, replay(pack)), "incorrect summary")
    return summary


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("paths", nargs="+", type=Path)
    cli.add_argument("--evidence", type=Path)
    cli.add_argument("--check", action="store_true")
    cli.add_argument("--residency", action="store_true", help="bind adjacent .before.json, .after.json and .status")
    cli.add_argument("--sha256", help="expected archive hash on public replay")
    args = cli.parse_args(argv)
    if args.check:
        if len(args.paths) != 1 or args.evidence is not None or args.residency:
            cli.error("use --check ARCHIVE [--sha256 DIGEST]")
        raw = args.paths[0].read_bytes()
        summary = check(raw, args.sha256)
    else:
        if len(args.paths) != 3 or not args.evidence or args.sha256 is not None:
            cli.error("use RUN REFERENCE OUTPUT --evidence DIRECTORY")
        root, reference, output = args.paths
        report = collect(root, reference, args.evidence, residency=args.residency)
        raw = gzip.compress(encoded(report), mtime=0)
        summary = check(raw)
        with output.open("xb") as stream:
            stream.write(raw)
    print(json.dumps(dict(sha256=digest(raw), summary=summary), sort_keys=True))
    return int(bool(summary["issues"]))


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, EOFError, KeyError, TypeError, ValueError) as error:
        print(f"Invalid run evidence ({error})", file=sys.stderr)
        sys.exit(2)
