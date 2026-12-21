#!/usr/bin/env python3
"""Replay the frozen primary and four combinations of multi-list and quota settings."""

import argparse
from collections import Counter
from pathlib import Path

from audit_pack import LIMITS, STORE, encoded, parse, require, sha, uint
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
        require(not {"filter.carry", "frames.replays"} & events.keys(), "unexpected frame carry")
        active = {k for k in events if k.startswith("multi.")}
        require(not active or (multi == "adaptive" and events.get("multi.adaptive")
                               and not {"multi.window", "multi.feedback", "multi.carry"} & active),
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
            and doc.get("search", "restart") == "restart" and doc.get("fetch", "off") == "off"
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


def proof_value(proof):
    """Validate factor thresholds before accepting a typed answer or over-cap proof."""
    cap = LIMITS["max_rows"]
    large = "at_least" in proof
    size = proof["at_least"] if large else proof["rows"]
    require(uint(size) and large == (size > cap), "inconsistent proof size")
    if "factors" in proof:
        product = 1
        require(proof["factors"], "empty factor proof")
        for factor in proof["factors"]:
            require(product > 0 and len(factor) == 1, "inconsistent factor")
            limit = cap // product + 1
            (kind, n), = factor.items()
            require(uint(n) and ((kind == "at_least" and n == limit) or (kind == "rows" and n < limit)),
                    "incorrect factor threshold")
            product *= n
        require(product == size, "independent product differs from recorded size")
    if large:
        require("typed" not in proof and "rows" not in proof, "over-cap case claimed exact")
        return None
    typed = proof["typed"]
    require(isinstance(typed, list) and len(typed) == 2 and uint(typed[0])
            and typed[0] == size and sha(typed[1]), "missing typed reference")
    return typed


def check_physical(reference, outcomes, primary_digest):
    raw = reference.read_bytes()
    proof = parse(raw)
    require(proof["format"] == "wdbench-pos-pso-v1" and proof["scope"] == "pairs"
            and proof["cohort_sha256"] == COHORT and proof["base_sha256"] == STORE
            and proof["dispatch_sha256"] == primary_digest, "wrong proof scope")
    require(proof["directories"] == {
        "dictionary": "419c395069bb4f27e6bff1f86f61f1852a1fd18834cf5044d92cd2e0e976d9e7",
        "pos": "3dc7a054b15a491a77953713f6b6330e8af1f0d4cfb5dd48eee2c63b024b1a61",
        "pso": "fd67381d023ca1271e8c5bf54fa14ba6ed6a102c296a683c3c757244ab9c4d1b",
    }, "wrong index identities")
    roster = list(outcomes["main"]["http.off"])
    require(list(proof["cases"]) == roster and proof["selected"] == len(roster), "incomplete reference")
    expected = {k: proof_value(v) for k, v in proof["cases"].items()}
    checks = {}
    for name, trial in outcomes.items():
        for arm, records in trial.items():
            matched, over_cap = 0, Counter()
            within_cap, mismatch = {}, []
            for case, outcome in records.items():
                if isinstance(outcome, list):
                    if outcome == expected[case]:
                        matched += 1
                    else:
                        mismatch.append(case)
                elif expected[case] is None:
                    over_cap[outcome] += 1
                else:
                    within_cap[case] = outcome
            checks[f"{name}/{arm}"] = dict(matched=matched, mismatch=mismatch,
                                            failed_over_cap=over_cap, failed_within_row_cap=within_cap)
    return dict(sha256=digest(raw), typed=sum(x is not None for x in expected.values()),
                over_cap=sum(x is None for x in expected.values()), checks=checks)


def replay(root, reference=None):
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
    result = dict(format="wdbench-packed-matrix-v1", files=source, cohort_sha256=COHORT,
                  primary=primary, candidate=candidate, attempts=data, comparisons=comparisons,
                  lost_or_mismatched=failures)
    if reference:
        result["physical"] = check_physical(reference, outcomes, source["main"])
        failures.extend("physical/" + key for key, value in result["physical"]["checks"].items()
                        if value["mismatch"])
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="contains wd-main/public.json and the four wd-*/public.json trials")
    parser.add_argument("output", type=Path)
    parser.add_argument("--reference", type=Path, help="independent POS and PSO proof for the primary with --all")
    args = parser.parse_args()
    result = replay(args.directory, args.reference)
    with args.output.open("xb") as out:
        out.write(encoded(result))
    if result["lost_or_mismatched"]:
        raise SystemExit("lost or mismatched completions, see retained report")
