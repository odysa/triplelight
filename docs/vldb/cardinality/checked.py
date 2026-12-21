"""Check an additional control without replacing the failed primary control gate."""
import argparse
from collections import Counter
import json
from pathlib import Path

from . import acquire, comparison, followup, java, report, screen
from .capture import canonical
from audit_pack import LIMITS, require
from prepare import digest


def controls(record, stages, supplemental, ordinary):
    """The extra reading can resolve only the single timed-out control."""
    subset = [k for k in record["controls"] if record["shapes"][k][0] != "algebra"]
    star = [k for k in subset if record["shapes"][k][0] == "stars"]
    require(len(subset) == 13 and len(star) == 6, "different control shapes")
    timed = followup.CONTROL
    require(stages["join"][timed]["status"] == "timeout" and set(supplemental) & set(subset) == {timed},
            "unexpected control substitution")
    augmented = dict(stages["join"])
    augmented[timed] = supplemental[timed]
    return dict(scan=screen.controls(stages["scan"], star, ordinary),
                join=screen.controls(augmented, subset, ordinary))


def reconcile(folder, diagnostic=None):
    target = diagnostic if diagnostic is not None else folder
    record = acquire.registration()
    primary = screen.inspect(folder)
    receipt, stages = comparison.collect(folder, record)
    extra = followup.read(folder, target)
    ordinary, earlier, lower, _ = report.anchors()
    checked = controls(record, stages, extra, ordinary)
    answers, overlap, conflicts = comparison.combine(stages)
    original = {k: n for k, (_, n) in answers.items()}
    require(original.keys().isdisjoint(extra), "previously successful primary entry")
    additions = {k: row["rows"] for k, row in extra.items() if row["rows"] is not None}
    sizes = original | additions
    disputes = {}
    checks = Counter()
    for k, n in additions.items():
        if k in earlier:
            if n != earlier[k][1]:
                disputes.setdefault(k, {})["earlier"] = [n, earlier[k][1]]
            else:
                checks["earlier"] += 1
        if k in lower:
            if n <= LIMITS["max_rows"]:
                disputes.setdefault(k, {})["row_limit"] = n
            else:
                checks["row_limit"] += 1
    result = dict(format="wd-direct-supplement-v1", primary=receipt, original_strict_failure=screen.conflicts(primary),
                  original_disagreements=primary["disputes"], cross_checks=overlap, cross_disagreements=conflicts,
                  controls_with_supplement=checked, diagnostic_matches=checks, diagnostic_disagreements=disputes,
                  diagnostic_receipt_sha256=digest((target / "diagnostic.json").read_bytes()),
                  diagnostic_statuses=Counter(r["status"] for r in extra.values()),
                  primary_exact=len(original), diagnostic_only=len(additions), together=len(sizes),
                  primary_sizes_sha256=digest(canonical(original)), augmented_sizes_sha256=digest(canonical(sizes)))
    return result, original, additions


def blocked(data):
    controls = data["controls_with_supplement"]
    return bool(data["original_disagreements"] or data["cross_disagreements"] or data["diagnostic_disagreements"]
                or any(controls[name]["differences"] or controls[name]["assigned"] != required
                       or controls[name]["statuses"] != {"match": required}
                       for name, required in (("scan", 6), ("join", 13))))


def subject_counts(folder):
    """Gate only the complete subject scan, without admitting a residual-only measurement."""
    primary = screen.inspect(folder)
    record = acquire.registration()
    receipt, batch = comparison.collect(folder, record)
    require(receipt == primary["receipt"] and not primary["disputes"] and not primary["method_differences"],
            "subject evidence conflict")
    control = primary["controls"]["scan"]["syntactically_supported"]
    require(control["assigned"] == 6 and control["statuses"] == {"match": 6} and not control["differences"],
            "incomplete subject controls")
    return {k: r["rows"] for k, r in batch["scan"].items() if r["rows"] is not None}


def counts(folder, *, include_diagnostic=False, diagnostic=None):
    """Return original exact counts by default only after the additional control has passed."""
    require(type(include_diagnostic) is bool, "ambiguous reading scope")
    data, original, additions = reconcile(folder, diagnostic)
    require(not blocked(data), "unresolved supplemental control or discrepancy")
    return original | additions if include_diagnostic else original


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path, nargs="?", default=java.EVIDENCE)
    cli.add_argument("--diagnostic", type=Path)
    args = cli.parse_args()
    result, _, _ = reconcile(args.folder, args.diagnostic)
    print(json.dumps(result, sort_keys=True, indent=2))
    raise SystemExit(int(blocked(result)))
