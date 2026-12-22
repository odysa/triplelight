"""Admit verified path sizes separately for the initial, retry and secondary stages."""
import argparse
import json
from collections import Counter
from pathlib import Path

from . import calibration, java, report, volume_acquire, volume_comparison, volume_failure, volume_io, volume_plan
from .capture import MAIN, ORDER, canonical
from audit_pack import require, same, uint
from prepare import digest

RECEIPT = "cb91d613316d357e3c4b60085fa52c1ff8dae64e501ba6b775f84b4bc47c75e5"
STAGES = ("primary", "repeat", "secondary")


def partition(records):
    result = {phase: {} for phase in STAGES}
    seen = set()
    for row in records:
        if row["status"] != "count":
            continue
        key = row["key"]
        require(key not in seen and uint(row["rows"]), "duplicate or invalid path answer")
        seen.add(key)
        result[row["phase"]][key] = ("hdt_path_" + row["phase"], row["rows"])
    return result


def verify(folder):
    """Require both the registered comparison and the exact published capture."""
    require(digest((folder / "capture.json").read_bytes()) == RECEIPT, "different path receipt")
    volume_failure.diagnostic(folder, RECEIPT)
    record = volume_acquire.registration()
    checked = volume_comparison.compare(folder)
    require(not volume_comparison.errors(checked), "failed typed controls or conflicting counts")
    require(not any(v["disagreements"] for v in checked["secondary"].values()), "secondary conflict")
    receipt, rows = volume_comparison.collect(folder, record)
    require(same(receipt, checked["receipt"]), "changed path capture")
    return record, checked, partition(rows)


def sources(folder=volume_io.EVIDENCE, *, include_repeat=False, include_secondary=False):
    """Select numeric answers after the registered gate, preserving their source."""
    require(type(include_repeat) is bool and type(include_secondary) is bool, "ambiguous stage")
    _, _, groups = verify(folder)
    selected = dict(groups["primary"])
    if include_repeat:
        selected.update(groups["repeat"])
    if include_secondary:
        selected.update(groups["secondary"])
    return selected


def counts(folder=volume_io.EVIDENCE, *, include_repeat=False, include_secondary=False):
    selected = sources(folder, include_repeat=include_repeat, include_secondary=include_secondary)
    return {key: size for key, (_, size) in selected.items()}


def wide_check(packet, wide):
    """The legacy ledger accepts only u64. A larger size cannot agree with any recorded u64."""
    for profile in packet["profiles"].values():
        for key, (_, n, _, body) in zip(ORDER, profile, strict=True):
            require(key not in wide or (n is None and body is None), "wide result versus existing length")
    return len(wide)


def status(side):
    return dict(available=sum(x["queries"] for x in side["observed"].values()),
                verified=sum(x["queries"] for x in side["independent"].values()),
                verified_rows=sum(x["rows"] for x in side["independent"].values()),
                missing=side["no_size_reference"])


def summarize(packet, all_sizes):
    ledger = report.score(packet, all_sizes)
    require(not report.errors(ledger), "inconsistent cumulative ledger")
    http = MAIN.replace("-ids-", "-http-")
    return dict(sha256=digest(canonical(ledger)),
                ids=status(ledger["jobs"][MAIN]["ids_count_only"]),
                http=status(ledger["jobs"][http]["http_array_only"]))


def profile(record, rows):
    """Disclose workload and transitions within each frozen stratum."""
    assigned = {key: (cohort, key.split("/")[0]) for cohort in ("controls", "focus", "secondary")
                for key in record[cohort]}
    require(len(assigned) == len(record["roster"]), "overlapping cohorts")
    work, first = {}, {}
    for row in rows:
        key, phase, status = row["key"], row["phase"], row["status"]
        cohort, family = assigned[key]
        group = work.setdefault(cohort, {}).setdefault(family, {})
        stage = group.setdefault(phase, dict(statuses=Counter(), accepted=Counter(), activity=Counter()))
        if phase == "repeat":
            transition = first[key] + " -> " + status
            stage.setdefault("transitions", Counter())[transition] += 1
        else:
            first[key] = status
        stage["statuses"][status] += 1
        metrics = stage["activity"]
        for label, amount in row["metrics"].items():
            metrics[label] = max(metrics[label], amount) if label == "peak_live" else metrics[label] + amount
        if status == "count":
            n = row["rows"]
            size = "empty" if not n else "above" if n > report.LIMITS["max_rows"] else "positive_within"
            stage["accepted"][size] += 1
            stage["accepted"]["rows"] += n
    return work


def release(folder=volume_io.EVIDENCE, direct=java.EVIDENCE):
    record, checked, groups = verify(folder)
    packet, _ = volume_plan.prior()
    data, original, diagnostic = calibration.verify(direct)
    require(not calibration.blocked(data), "prior direct calibration failed")
    wide = {k for k, n in (original | diagnostic).items() if not uint(n)}
    seen = {}
    snapshots = {"historical": summarize(packet, seen)}
    for name, counts in (("calibrated", original), ("diagnostic", diagnostic)):
        extra = {k: (name, n) for k, n in counts.items() if k not in wide}
        require(seen.keys().isdisjoint(extra), "overlapping direct stages")
        seen.update(extra)
        snapshots[name] = summarize(packet, seen)
    phases = {}
    for name in STAGES:
        answers = groups[name]
        require(seen.keys().isdisjoint(answers), "overlapping path stages")
        sizes = {k: n for k, (_, n) in answers.items()}
        included = {cohort: len(sizes.keys() & set(record[cohort])) for cohort in ("controls", "focus", "secondary")}
        require(sum(included.values()) == len(sizes), "size outside the roster")
        phases[name] = dict(cohorts=included, queries=len(sizes), counts_sha256=digest(canonical(sizes)),
                            by_family=Counter(k.split("/")[0] for k in sizes),
                            above_rows=sum(n > report.LIMITS["max_rows"] for n in sizes.values()),
                            empty=sum(n == 0 for n in sizes.values()))
        seen.update(answers)
        snapshots[name] = summarize(packet, seen)
    return dict(format="wd-path-supplement-v1", capture_sha256=RECEIPT,
                heap_cases=volume_failure.diagnostic(folder, RECEIPT),
                panel=profile(record, volume_comparison.collect(folder, record)[1]),
                comparison_sha256=digest(canonical(checked)), direct_calibration_sha256=digest(canonical(data)),
                outside_u64_without_observations=wide_check(packet, wide), phases=phases, cumulative=snapshots)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path, nargs="?", default=volume_io.EVIDENCE)
    cli.add_argument("--direct", type=Path, default=java.EVIDENCE)
    opts = cli.parse_args()
    print(json.dumps(release(opts.folder, opts.direct), sort_keys=True, indent=2))
