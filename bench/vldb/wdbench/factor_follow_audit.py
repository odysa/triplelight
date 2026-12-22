"""Post-hoc sensitivity of probe totals to the largest direct input."""

import argparse
import json
from pathlib import Path

from factor_diagnostic import encoded, write
from factor_follow_verified import MODES
from factor_race_report import probes
from factor_scope import digest, require
from factor_verified import assignment
from run import unique_object

CHECKED = ("status", "aborted", "body", "typed", "plan", "memory")


def control(directory, mode, keys):
    rows = {}
    for path in sorted(directory.glob(f"*-{mode}.json")):
        for record in json.loads(path.read_bytes(), object_pairs_hook=unique_object):
            key = record["query"]
            require(key in keys and key not in rows)
            require(record["status"] == "ok" and record["plan"])
            rows[key] = {field: record[field] for field in CHECKED}
    require(set(rows) == keys)
    return rows


def sensitivity(calls):
    """Rank by direct probes. Resolve ties by original ascending case rank."""
    largest = max(range(len(calls)), key=lambda i: calls[i]["direct"])
    total = {mode: sum(row[mode] for row in calls) for mode in MODES}
    without = {mode: n - calls[largest][mode] for mode, n in total.items()}
    ratios = {}
    for mode in ("direct", "joined"):
        observations = [row["follow"] / row[mode] for row in calls if row[mode] > 0]
        ratios[mode] = dict(positive_denominators=len(observations), minimum=min(observations, default=None),
                            maximum=max(observations, default=None))
    return dict(total=total, without_largest_direct=without, ratios=ratios)


def compare(jobs, previous, current):
    keys = {digest(job.query) for job in jobs}
    require(len(keys) == len(jobs))
    verified = {}
    controls = {mode: control(current, mode, keys) for mode in MODES}
    for mode in ("direct", "joined"):
        require(control(previous, mode, keys) == controls[mode])
        verified[mode] = digest(encoded(controls[mode]))
    groups = {}
    for source in ("typed", "blank"):
        calls = [{mode: probes(controls[mode][digest(j.query)]["plan"]) for mode in MODES}
                 for j in jobs if j.source == source]
        groups[source] = sensitivity(calls)
    return dict(groups=groups, matched=len(jobs), controls=verified)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("queries", "receipts", "previous", "current", "output"):
        parser.add_argument(field, type=Path)
    args = parser.parse_args()
    jobs = list(assignment(args.queries, args.receipts))
    write(args.output, compare(jobs, args.previous, args.current))
