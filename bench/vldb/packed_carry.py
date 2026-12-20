#!/usr/bin/env python3
"""Reconcile HTTP frame diagnostics for fence or feedback versus carry."""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

from packed_report import summarize


def require(condition, message):
    if not condition:
        raise ValueError(message)


def traces(lines, kind, policy):
    replay = None
    for line in lines:
        if line.startswith("packed_carry "):
            require(replay is None and policy == "carry", "orphaned replay")
            replay = int(line.removeprefix("packed_carry replays="))
            require(replay >= 0, "invalid replay count")
        if line.startswith("packed_" + kind + " "):
            fields = dict(part.split("=", 1) for part in line.split()[1:])
            method = "policy" if kind == "multi" else "mode"
            require(fields.pop(method) == policy, "unexpected policy")
            require((policy == "carry") == (replay is not None), "missing replay counter")
            values = {key: int(n) for key, n in fields.items()}
            require(all(n >= 0 for n in values.values()), "invalid trace counter")
            yield replay or 0, values
            replay = None
    require(replay is None, "incomplete frame trace")


def reconcile(before, after, kind, control):
    stats = Counter()
    left = traces(before, kind, control)
    right = traces(after, kind, "carry")
    for (_, first), (replays, second) in zip(left, right, strict=True):
        old = first.pop("visits")
        new = second.pop("visits")
        direct = first.pop("direct_frames") - second.pop("direct_frames")
        require(first == second, "target population or feedback counters changed")
        require(new + replays == old, "read reduction differs from saved visits")
        require(0 <= direct <= replays, "invalid direct read difference")
        require(new <= first["target_blocks"], "more visits than target blocks")
        stats.update(calls=1, requested=old, checked=new, replays=replays, direct_saved=direct,
                     blocks=first["target_blocks"])
    return stats


def compare(first, second):
    kind = "multi" if second["multi"] == "carry" else "filter"
    option = "multi" if kind == "multi" else "filter_mode"
    control = "feedback" if kind == "multi" else "fence"
    require(first[option] == control and second[option] == "carry", "expected a matched control")
    settings = ("binaries", "manifest_sha256", "query_sha256", "cache_mib", "cache_scope",
                "os_pages", "boot", "stats", "rayon_threads", "packed_source", "reference",
                "filter_mode", "multi", "bgp_seed", "borrow")
    require(first.get("fetch", "off") == second.get("fetch", "off"), "read planner changed")
    require(first.get("search", "restart") == second.get("search", "restart"), "search changed")
    require(all(first[k] == second[k] for k in settings if k != option), "settings changed")
    for trial in (first, second):
        require(not summarize(trial, "off")["failed_attempts"], "failed answer check")
    left, right = first["diagnostics"], second["diagnostics"]
    require(list(left) == list(right), "arms changed")
    result = {}
    for arm in left:
        inputs = list(left[arm])
        require(inputs == list(right[arm]) == ["pools", *first["query_sha256"]], "suite order changed")
        per_query = {key: reconcile(left[arm][key], right[arm][key], kind, control)
                     for key in first["query_sha256"]}
        totals = Counter()
        for counts in per_query.values():
            totals.update(counts)
        result[arm] = dict(totals=totals, by_query=per_query)
    require(any(data["totals"]["calls"] for data in result.values()), "no checked activations")
    return dict(control=control, diagnostics="separate HTTP pass", arms=result)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("control", "candidate", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    old, new = args.control.read_bytes(), args.candidate.read_bytes()
    report = compare(json.loads(old), json.loads(new))
    report.update(control_sha256=sha256(old).hexdigest(), carry_sha256=sha256(new).hexdigest())
    with args.output.open("x") as output:
        output.write(json.dumps(report, indent=2) + "\n")
