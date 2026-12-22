"""Bound uncapped work categories without admitting partial counts."""
import argparse
from collections import Counter
import json
from pathlib import Path

from . import java, separator_censor as censor, separator_comparison as compare, separator_observed as observed
from .capture import canonical
from audit_pack import require
from prepare import digest


def tally(predictions, rows, groups):
    require(list(predictions) == list(rows), "wrong prediction order")
    events = {k: censor.cell(i, predictions[k], pair) for i, (k, pair) in enumerate(rows.items())}
    disputes = {event["ordinal"]: event["discrepancies"] for event in events.values() if event["discrepancies"]}
    return dict(issues=disputes, statuses=Counter(v["statuses"] for v in events.values()),
                cohorts={name: censor.combine([events[k] for k in keys]) for name, keys in groups.items()},
                ordered=list(events.values()))


def report(folder):
    receipt, registration, rows = compare.read(folder)
    checks, _ = compare.compare(folder, java.EVIDENCE)
    predictions = observed.signatures(registration)
    groups = {name: registration[name] for name in ("assignment", "focus", "comparison", "controls")}
    groups["single_first"] = groups["assignment"][::2]
    groups["split_first"] = groups["assignment"][1::2]
    groups["jointly_exact"] = [k for k, p in rows.items() if observed.jointly_exact(p["single"], p["split"])]
    groups["one_count"] = [k for k, p in rows.items() if sum(v["status"] == "count" for v in p.values()) == 1]
    return dict(format="separator-censored-v1", receipt=receipt, assignment=observed.PIN,
                strict_all_thirteen=checks["strict_all_thirteen"], calibrated_block=compare.blocked(checks),
                comparison_sha256=digest(canonical(checks)), **tally(predictions, rows, groups))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path)
    args = cli.parse_args()
    result = report(args.folder)
    print(json.dumps(result, sort_keys=True, indent=2))
    raise SystemExit(int(bool(result["issues"]) or result["calibrated_block"]))
