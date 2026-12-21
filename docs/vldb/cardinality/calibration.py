"""Separately account for a completed control on an additional atom order."""
import argparse
from collections import Counter
import json
from pathlib import Path

from . import checked, first_edge, followup, java, report
from .capture import canonical
from audit_pack import require
from prepare import digest


def validate_attempts(rows, expected):
    matches, disagreements = [], {}
    for name, row in rows.items():
        if row["rows"] is None:
            continue
        if row["rows"] != expected:
            disagreements[name] = dict(observed=row["rows"], reference=expected)
        else:
            matches.append(name)
    return dict(matches=matches, disagreements=disagreements,
                statuses=Counter(r["status"] for r in rows.values()))


def verify(folder, order=None):
    target = order if order is not None else folder
    gates, primary, additions = checked.reconcile(folder)
    require(checked.blocked(gates) and gates["original_strict_failure"], "expected two refused gates")
    control = followup.CONTROL
    ordinary = report.anchors()[0]
    require(control not in primary and control not in additions, "unexpected original answer")
    attempts = first_edge.read(folder, target)
    test = validate_attempts(attempts, ordinary[control][1][0])
    controls = gates["controls_with_supplement"]
    require(controls["scan"]["statuses"] == {"match": 6}
            and controls["join"]["statuses"] == {"match": 12, "timeout": 1}, "altered calibration history")
    data = dict(format="wd-residual-control-v1", historical_failures=2, original_controls=controls,
                control=control, evidence=test, earlier_disagreements=bool(
                    gates["original_disagreements"] or gates["cross_disagreements"]
                    or gates["diagnostic_disagreements"] or any(v["differences"] for v in controls.values())),
                order_sha256=digest((target / "order.json").read_bytes()),
                checked_sha256=digest(canonical(gates)), primary=len(primary), diagnostic_additions=len(additions),
                together_excluding_reordered_control=len(primary) + len(additions))
    return data, primary, additions


def blocked(data):
    test = data["evidence"]
    return bool(data["earlier_disagreements"] or test["disagreements"] or not test["matches"])


def counts(folder, *, include_diagnostic=False):
    """Only original measurements, plus separately requested sixfold additions."""
    require(type(include_diagnostic) is bool, "ambiguous reading scope")
    data, primary, additions = verify(folder)
    require(not blocked(data), "no independent match or an unresolved conflict")
    return primary | additions if include_diagnostic else primary


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path, nargs="?", default=java.EVIDENCE)
    cli.add_argument("--order", type=Path)
    args = cli.parse_args()
    result, _, _ = verify(args.folder, args.order)
    print(json.dumps(result, indent=2, sort_keys=True))
    raise SystemExit(int(blocked(result)))
