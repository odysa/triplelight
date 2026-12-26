"""Separate post-hoc typed agreement for W1. Keep all original primary judgments intact."""

import argparse
from collections import Counter
import json
from pathlib import Path
import sys

from . import gap_compare as primary, gap_roster, gap_supplement
from audit_pack import FAILURES, encoded, fingerprint, require, uint
from prepare import digest


def assess(row, expected):
    """Join a verified primary frame to one disjoint [rows, typed hash, blank labels] commitment."""
    require(isinstance(expected, list) and len(expected) == 3 and fingerprint(expected[:2])
            and uint(expected[2], 1) and expected[2] <= expected[0], "invalid isolated reference")
    status = row["status"]
    if status != "ok":
        require(status in FAILURES and row["reference"] == "incomplete" and not row.keys() & {"typed", "blank_nodes"},
                "partial supplementary claim")
        result = dict(status=status)
        count = primary.count(row)
        if count is not None:
            require(uint(count), "bad reported count")
            result["count_only"] = "tie" if count == expected[0] else "disagree"
        return result
    require(row["reference"] == "unverified" and fingerprint(row["typed"])
            and uint(row.get("blank_nodes", 0)) and row.get("blank_nodes", 0) <= row["typed"][0],
            "target already scored or malformed")
    observed = primary.answer(row)
    differences = [field for field, x, y in zip(("rows", "typed_sha256", "blank_nodes"),
                                                observed, expected, strict=True) if x != y]
    return dict(status=status, agreement=not differences, differences=differences)


def join(rows, targets):
    """Read-only agreement on the explicit denominator, independent of W1 arm and timing."""
    require(targets.keys() <= rows.keys() and all(k == rows[k]["case"] for k in targets),
            "missing or substituted supplementary assignment")
    cases = {k: assess(rows[k], expected) for k, expected in targets.items()}
    complete = [k for k, v in cases.items() if v["status"] == "ok"]
    disagreements = [k for k in complete if not cases[k]["agreement"]]
    disputes = [k for k, v in cases.items() if v.get("count_only") == "disagree"]
    return dict(assigned=len(targets), complete=len(complete), agreed=len(complete) - len(disagreements),
                disagreements=disagreements, count_disputes=disputes,
                statuses=Counter(r["status"] for r in cases.values()), cases=cases)


def overlap(keys, matches):
    """Include the all-zero mask. The denominator is always the full specified set."""
    masks = Counter("".join("1" if k in matches[slot] else "0" for slot in primary.ORDER) for k in sorted(keys))
    return dict(assigned=len(keys), masks=masks, any_run=len(keys) - masks["0000"], all_four=masks["1111"],
                both_ids=sum(n for mask, n in masks.items() if mask.startswith("11")),
                both_http=sum(n for mask, n in masks.items() if mask.endswith("11")))


def compare(packs, roster_sha256):
    base = primary.compare(packs)
    groups = gap_supplement.load()
    targets = {k for group in groups.values() for k in group}
    original, added, slots = {}, {}, {}
    clean = base["clean"]
    for slot in primary.ORDER:
        rows = {r["case"]: r for r in packs[slot]["samples"]}
        before = base["runs"][slot]
        groups_seen = {name: join(rows, cases) for name, cases in groups.items()}
        original[slot] = {k for k, r in rows.items() if primary.outcome(r) == "match"}
        added[slot] = {k for group in groups_seen.values() for k, r in group["cases"].items() if r.get("agreement")}
        require(original[slot].isdisjoint(targets) and before["verified"] == len(original[slot]),
                "primary and post-hoc results overlap")
        clean &= not any(g["disagreements"] or g["count_disputes"] for g in groups_seen.values())
        slots[slot] = dict(
            assigned=len(rows), primary_complete=before["complete"], primary_verified=before["verified"],
            primary_outcomes=before["outcomes"], primary_answer_sha256=before["answer_sha256"],
            supplementary=groups_seen, supplementary_agreed=len(added[slot]),
            union_agreed=len(original[slot]) + len(added[slot]),
            refused_pair_primary_outcome=primary.outcome(rows[gap_supplement.REFUSAL]),
        )
    combined = {k: original[k] | added[k] for k in primary.ORDER}
    keys = [r["case"] for r in packs["A-ids"]["samples"]]
    return dict(
        format="wdbench-w1-supplementary-agreement-v1", roster_sha256=roster_sha256,
        primary_report_sha256=digest(encoded(base)), primary_clean=base["clean"], clean=clean,
        isolated_v3_sha256=primary.V3, supplement_sha256=gap_supplement.PIN,
        order=list(primary.ORDER), assigned_per_run=len(keys), primary_references=1249,
        supplementary_targets=len(targets) + 1, supplementary_references=len(targets),
        union_references=1249 + len(targets), reference_refusals={gap_supplement.REFUSAL: "oversized_rows"},
        slots=slots,
        overlap=dict(primary=overlap(keys, original), supplementary=overlap(targets, added),
                     union=overlap(keys, combined),
                     by_source={name: overlap(subset, added) for name, subset in groups.items()}),
    )


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("archives", type=Path, nargs=4, metavar="PACK", help=", ".join(primary.ORDER))
    cli.add_argument("--roster", required=True, type=Path)
    cli.add_argument("--roster-sha256", required=True)
    action = cli.add_mutually_exclusive_group(required=True)
    action.add_argument("--output", type=Path)
    action.add_argument("--check", type=Path)
    cli.add_argument("--sha256", help="expected public report digest on replay")
    args = cli.parse_args(argv)
    if args.sha256 is not None and not args.check:
        cli.error("--sha256 requires --check")
    result = compare(gap_roster.locked(args.archives, args.roster, args.roster_sha256), args.roster_sha256)
    raw = encoded(result)
    if args.check:
        require(raw == args.check.read_bytes() and (args.sha256 is None or args.sha256 == digest(raw)),
                "different supplementary agreement")
    else:
        with args.output.open("xb") as stream:
            stream.write(raw)
    print(json.dumps(dict(sha256=digest(raw), clean=result["clean"])))
    return int(not result["clean"])


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, EOFError, KeyError, TypeError, ValueError):
        print("Rejected W1 evidence or supplementary report", file=sys.stderr)
        sys.exit(2)
