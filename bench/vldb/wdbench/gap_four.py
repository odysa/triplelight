"""Compare W1 clocks within each interface on the exact same four-way verified IDs."""

import argparse
import json
from pathlib import Path
import sys

from . import gap_attempts, gap_compare as primary, gap_roster, paired_metrics as metrics
from audit_pack import encoded, require
from prepare import digest

LIMITS = gap_attempts.CAPS | {"memory_limit"}


def denominator(summary, common):
    """Disjoint dispositions per slot, including matches dropped by the four-way join."""
    outcomes = summary["outcomes"]
    limits, blocked = {}, {}
    for reason, count in sorted(outcomes.items()):
        if reason not in {"verified_match", "mismatch", "no_reference", "unattempted"}:
            (limits if reason in LIMITS else blocked)[reason] = count
    rest = dict(verified_outside_common=summary["correct"] - common,
                mismatch=outcomes.get("mismatch", 0), no_reference=outcomes.get("no_reference", 0),
                unattempted=summary["unattempted"])
    require(min(rest.values()) >= 0 and
            common + sum(rest.values()) + sum(limits.values()) + sum(blocked.values()) == summary["selected"],
            "inconsistent assignment counts")
    return dict(selected=summary["selected"], common_verified=common, **rest, limits=limits, blocked=blocked)


def contrast(rows, mode, keys, pair):
    """Compare stock to policy regardless of collection order. Use exact signed integer deltas."""
    field = mode + "_ns"
    a, p = [[rows[slot + "-" + mode][k][field] for k in keys] for slot in ("A", "P")]
    deltas = [right - left for left, right in zip(a, p, strict=True)]
    shared = set(keys)
    matches = pair["matches"]
    require(len(shared) == len(keys) <= matches["retained"] == pair["equal_verified"]["n"],
            "inconsistent verified intersection")
    return dict(
        pair_verified={k: matches[k] for k in ("left_verified", "right_verified", "retained", "neither",
                                              "gained", "lost", "net", "gained_ids", "lost_ids")},
        clock=field, A=metrics.distribution(a), P=metrics.distribution(p),
        p_minus_a_ns=deltas, signed_ns=metrics.distribution(deltas),
        gains_ns=metrics.distribution(d for d in deltas if d < 0),
        losses_ns=metrics.distribution(d for d in deltas if d > 0), ties=deltas.count(0),
        right_over_1_5x=[r for r in pair["equal_verified"]["right_over_1_5x"] if r[0] in shared],
    )


def compare(packs, roster_sha256):
    base = primary.compare(packs, timing=True)
    performance = base["performance"]
    rows = {name: {r["case"]: r for r in packs[name]["samples"]} for name in primary.ORDER}
    keys = [k for k in rows["A-ids"] if all(primary.outcome(run[k]) == "match" for run in rows.values())]
    require(len(keys) == base["all_four"]["verified"] and not set(keys).intersection(base["conflicting_answers"]),
            "different four-way verified IDs or answers")
    slots = {}
    for name, run in base["runs"].items():
        summary = performance["runs"][name.replace("-", "/")]["groups"]["all"]
        pins = {k: run[k] for k in ("archive_sha256", "receipt_sha256", "samples_sha256", "answer_sha256")}
        slots[name] = dict(**pins, **denominator(summary, len(keys)))
    pairs = {(p["left"], p["right"]): p["groups"]["all"] for p in performance["pairs"]}
    return dict(
        format="wdbench-w1-four-verified-v1", clean=base["clean"], roster_sha256=roster_sha256,
        paired_report_sha256=digest(encoded(base)), boot_sha256=base["binding"]["settings"]["boot_sha256"],
        isolated_v3_sha256=primary.V3, order=list(primary.ORDER), assigned_per_run=base["assigned_per_run"],
        query_manifest_sha256=base["binding"]["settings"]["query_manifest_sha256"],
        store_manifest_sha256=base["binding"]["settings"]["manifest_sha256"],
        primary_references=base["assigned_per_run"] - base["references"]["no_reference"],
        references=base["references"], slots=slots, common_ids=keys, common_ids_sha256=digest(encoded(keys)),
        modes={m: contrast(rows, m, keys, pairs["A/" + m, "P/" + m]) for m in ("ids", "http")},
    )


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("archives", type=Path, nargs=4, metavar="PACK", help=", ".join(primary.ORDER))
    cli.add_argument("--roster", required=True, type=Path)
    cli.add_argument("--roster-sha256", required=True)
    cli.add_argument("--paired-sha256", help="optional pin for the independently replayed gap_compare --timing report")
    action = cli.add_mutually_exclusive_group(required=True)
    action.add_argument("--output", type=Path)
    action.add_argument("--check", type=Path)
    cli.add_argument("--sha256", help="expected four-way report digest on replay")
    args = cli.parse_args(argv)
    if args.sha256 is not None and not args.check:
        cli.error("--sha256 requires --check")
    packs = gap_roster.locked(args.archives, args.roster, args.roster_sha256)
    report = compare(packs, args.roster_sha256)
    require(args.paired_sha256 is None or args.paired_sha256 == report["paired_report_sha256"],
            "different primary paired report")
    data = encoded(report)
    if args.check:
        require(args.check.read_bytes() == data and (args.sha256 is None or args.sha256 == digest(data)),
                "different four-way report")
    else:
        with args.output.open("xb") as stream:
            stream.write(data)
    print(json.dumps(dict(sha256=digest(data), clean=report["clean"], common=len(report["common_ids"]))))
    return int(not report["clean"])


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, EOFError, KeyError, TypeError, ValueError):
        print("Rejected W1 evidence or four-way comparison", file=sys.stderr)
        sys.exit(2)
