"""Admit path sizes only after testing the independent counter on prior typed answers."""
import argparse
from collections import Counter
import json
from pathlib import Path

from . import acquire, comparison, report, volume_acquire, volume_io, volume_plan
from .capture import MAIN
from audit_pack import parse, require, same, uint
from prepare import digest


def collect(directory, record):
    receipt = parse((directory / "capture.json").read_bytes())
    raw = (directory / "paths.out").read_bytes()
    graph, rows = volume_acquire.validate(raw, record)
    expected = dict(plan=volume_acquire.PIN, graph=graph, paths_sha256=digest(raw))
    require(same(receipt, expected), "path receipt mismatch")
    return receipt, rows


def phases(rows):
    """Preserve order and failed primaries. Never charge retries to the primary arm."""
    result, explicit, earlier = {}, {}, {}
    for phase in ("primary", "repeat", "secondary"):
        group = [r for r in rows if r["phase"] == phase]
        metrics = Counter()
        for row in group:
            metrics.update(row["metrics"])
            key = row["key"]
            if phase == "repeat":
                require(earlier[key] in volume_io.REVISIT and key not in explicit, "unnecessary repeat")
            else:
                require(key not in earlier, "duplicate primary")
                earlier[key] = row["status"]
            if row["status"] == "count":
                explicit[key] = ("hdt_path_" + phase, row["rows"])
        metrics["peak_live"] = max((r["metrics"]["peak_live"] for r in group), default=0)
        result[phase] = dict(attempts=len(group), statuses=Counter(r["status"] for r in group), activity=metrics)
    return result, explicit


def gate(keys, base, typed, answers):
    issues = {}
    for key in keys:
        row = base[key]
        source, expected = typed[key]
        require(source == "jena" and row[0] == "ok" and same(row[1:3], expected), "invalid typed control")
        value = answers.get(key)
        if value is None or value[1] != expected[0]:
            issues[key] = dict(typed_rows=expected[0], numeric=value)
    return dict(assigned=len(keys), passed=len(keys) - len(issues), failures=issues)


def cumulative(direct):
    registration = acquire.registration()
    receipt, records = comparison.collect(direct, registration)
    sizes, overlaps, conflicts = comparison.combine(records)
    review = comparison.compare(direct)
    require(not conflicts and not comparison.errors(review), "direct comparison not verified")
    return dict(receipt=receipt, duplicates=overlaps), {k: v for k, v in sizes.items() if uint(v[1])}


def compare(directory, direct=None):
    record = volume_acquire.registration()
    receipt, rows = collect(directory, record)
    work, answers = phases(rows)
    data, base = volume_plan.prior()
    typed, historical, threshold, _ = report.anchors()
    check = gate(record["controls"], base, typed, answers)
    out = dict(format="wd-path-sizes-v1", receipt=receipt, phases=work, controls=check)
    if check["failures"]:
        return out
    for label in ("focus", "secondary"):
        out[label] = {}
        for family in volume_plan.FAMILIES:
            cohort = [k for k in record[label] if k.startswith(family + "/")]
            out[label][family] = comparison.group(cohort, answers, base)
    prior = set(answers) & historical.keys()
    lower = set(answers) & threshold
    out["prior"] = dict(exact=len(prior), row_threshold=len(lower),
                        size_conflicts={k: [historical[k], answers[k]]
                                        for k in sorted(prior) if historical[k][1] != answers[k][1]},
                        row_threshold_conflicts={k: answers[k] for k in sorted(lower)
                                                 if answers[k][1] <= report.LIMITS["max_rows"]})
    if direct is not None:
        out["direct"], extra = cumulative(direct)
        require(not (set(extra) & set(answers)), "direct and path cases overlap")
        answers.update(extra)
    ledger = report.score(data, answers)
    out.update(ledger=ledger, main=ledger["jobs"][MAIN]["ids_count_only"]["no_size_reference"])
    return out


def errors(data):
    if data["controls"]["failures"]:
        return True
    if data["prior"]["size_conflicts"] or data["prior"]["row_threshold_conflicts"]:
        return True
    return report.errors(data["ledger"]) or any(v["disagreements"] for v in data["focus"].values())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", nargs="?", type=Path, default=volume_io.EVIDENCE)
    parser.add_argument("--direct", type=Path)
    args = parser.parse_args()
    result = compare(args.folder, args.direct)
    print(json.dumps(result, sort_keys=True, indent=2))
    raise SystemExit(int(errors(result)))
