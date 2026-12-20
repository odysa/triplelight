#!/usr/bin/env python3
"""Replay the frozen primary and four combinations of multi-list and quota settings."""

import argparse
from collections import Counter
from pathlib import Path

from audit_pack import encoded, parse, require
from packed_compare import checked_outcomes, unpack, validate
from prepare import digest


# Ordered mapping from query key to structural class, rederived by packed_compare
# before public export. Pin all 184 positions so dropped failures cannot disappear.
COHORT = "e2c4d1efc37484f8028576098e036c78cb697584b13e4f83bd3a3d60d1e18dfd"
TRIALS = ("main", "off-local", "off-loan", "adaptive-local", "adaptive-loan")
MODES = ("http", "ids")
ARMS = ("off", "stream", "full", "adaptive")


def summary(records, arm, multi, borrow):
    status, calls, activated, completed = (Counter() for _ in range(4))
    for row in records:
        status[row["status"]] += 1
        events = row["events"]
        require(arm != "off" or not events, "disabled control dispatched")
        require(arm != "plain" or all(k.startswith("seed.") for k in events), "plain control read masks")
        require(borrow or not events.get("scratch.borrowed"), "unrequested quota loan")
        active = {k for k in events if k.startswith("multi.")}
        require(not active or (multi == "adaptive" and events.get("multi.adaptive")
                               and not {"multi.window", "multi.feedback"} & active),
                "unexpected multi-list policy")
        calls.update(events)
        hits = [k for k, n in events.items() if n and not k.startswith("frames.")]
        activated.update(hits)
        if row["status"] == "ok":
            completed.update(hits)
    return dict(status=status, counters=calls, queries=activated, completed=completed)


def compare(before, after):
    """Retain changed failures separately. Two failures never imply matching answers."""
    require(list(before) == list(after), "incomparable scopes")
    result = dict(equal=0, unchanged_failure=0, lost={}, gained={}, changed_failure={}, mismatch=[])
    for case, old in before.items():
        new = after[case]
        if isinstance(old, list):
            if not isinstance(new, list):
                result["lost"][case] = new
            elif old != new:
                result["mismatch"].append(case)
            else:
                result["equal"] += 1
        elif isinstance(new, list):
            result["gained"][case] = old
        elif old != new:
            result["changed_failure"][case] = [old, new]
        else:
            result["unchanged_failure"] += 1
    return result


def read_trial(name, doc):
    validate(doc)
    require(doc["cohort"] == "pairs" and digest(encoded(doc["shapes"])) == COHORT,
            "expected the complete 184-query cohort")
    multi = "adaptive" if name.startswith("adaptive-") else "off"
    borrow = name.endswith("-loan")
    require(doc.get("multi") == multi and doc.get("borrow") is borrow
            and doc["filter_mode"] == "hybrid" and doc.get("order") == "pair", "controls changed")
    arms = ["off"] if name == "main" else list(ARMS)
    if name.endswith("-local"):
        arms.insert(1, "plain")
    require(list(doc["binaries"]) == list(MODES) and doc["arms"] == arms, "incomplete arms")
    answers, statistics = {}, {}
    for key, entries in doc["attempts"].items():
        mode, arm = key.split(".")
        rows = unpack(entries, doc["shapes"], mode == "http")
        answers[key] = checked_outcomes(rows, doc["shapes"])
        statistics[key] = summary(rows, arm, multi, borrow)
    return answers, statistics


def replay(root):
    source, data, outcomes = {}, {}, {}
    candidate = None
    for name in TRIALS:
        raw = (root / ("wd-" + name) / "public.json").read_bytes()
        doc = parse(raw)
        source[name] = digest(raw)
        outcomes[name], data[name] = read_trial(name, doc)
        if name == "main":
            primary = doc["binaries"]
        elif candidate is None:
            candidate = doc["binaries"]
            require(all(primary[m] != candidate[m] for m in MODES), "repeated primary binary")
        else:
            require(candidate == doc["binaries"], "candidate binaries changed")

    comparisons = {}
    for name, trial in outcomes.items():
        for key, answers in trial.items():
            mode, arm = key.split(".")
            if name != "main":
                comparisons[f"main/{name}/{key}"] = compare(outcomes["main"][mode + ".off"], answers)
            if mode == "ids":
                comparisons[f"interfaces/{name}/{arm}"] = compare(trial["http." + arm], answers)
            if arm not in ("off", "plain"):
                if name.endswith("-loan"):
                    other = outcomes[name.replace("-loan", "-local")]
                    comparisons[f"loan/{name}/{key}"] = compare(other[key], answers)
                if name.startswith("adaptive-"):
                    other = outcomes[name.replace("adaptive-", "off-")]
                    comparisons[f"multi/{name}/{key}"] = compare(other[key], answers)
    failures = [key for key, diff in comparisons.items() if diff["mismatch"] or diff["lost"]]
    return dict(format="wdbench-packed-matrix-v1", files=source, cohort_sha256=COHORT,
                primary=primary, candidate=candidate, attempts=data, comparisons=comparisons,
                lost_or_mismatched=failures)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="contains wd-main/public.json and the four wd-*/public.json trials")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    result = replay(args.directory)
    with args.output.open("xb") as out:
        out.write(encoded(result))
    if result["lost_or_mismatched"]:
        raise SystemExit("lost or mismatched completions, see retained report")
