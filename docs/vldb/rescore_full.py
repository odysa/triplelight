"""Recheck independent answers for full, timed WDBench runs without pooling workers."""

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path

from . import rescore
from .full_logs import runs

from audit_pack import encoded, require
from owned_protocol import CHECKED, JENA
from owned_report import quantiles
from prepare import digest

WEIGHTED = "c2rpqs/464"
BLANK = "c2rpqs/526"


def references(path):
    jena, earlier, supplement, extras = rescore.receipts(path)
    sources = {"jena": jena,
               "earlier_hdt_only": {k: v for k, v in earlier.items() if k not in jena},
               "supplement": supplement, "challenge_464": {WEIGHTED: extras[WEIGHTED]}}
    lookup = {k: (source, v) for source, entries in sources.items() for k, v in entries.items()}
    require(len(lookup) == 1219 and BLANK not in lookup, "ordinary reference count")
    identity = dict(jena_sha256=JENA["full"][1], earlier_hdt_sha256=CHECKED, supplement_sha256=rescore.ANSWERS,
                    ordinary={src: len(v) for src, v in sources.items()}, blank_526=extras[BLANK])
    return lookup, identity


def total(values):
    return dict(queries=len(values), rows=sum(values))


def score(attempts, lookup, identity):
    matches = {src: [] for src in identity["ordinary"]}
    mismatches, unreferenced, count_disputes = {}, {}, {}
    incomplete, count_only = Counter(), defaultdict(list)
    count_agreements, unscored_counts, challenges = {}, [], {}
    typed, matched = {}, {}
    for attempt in attempts:
        key, value, n = attempt.case, attempt.outcome, attempt.rows
        source, expected = lookup.get(key, (None, None))
        expected_rows = expected[0] if expected else None
        if key == BLANK:
            expected_rows = identity["blank_526"]["rows"]
        if isinstance(value, list):
            typed[key] = attempt
            if key == BLANK:
                mismatches[key] = dict(source="blank_526", expected_rows=expected_rows, actual=value,
                                       reason="ordinary capped bag cannot match the normalized blank-node reference")
            elif expected is None:
                unreferenced[key] = value
            elif value != expected:
                mismatches[key] = dict(source=source, expected=expected, actual=value)
            else:
                matches[source].append(n)
                matched[key] = attempt
        else:
            incomplete[value] += 1
            if n is not None:
                count_only[value].append(n)
                if expected_rows is None:
                    unscored_counts.append(n)
                elif expected_rows == n:
                    count_agreements[key] = n
                else:
                    count_disputes[key] = dict(expected=expected_rows, actual=n)
        if key in (WEIGHTED, BLANK):
            challenges[key] = dict(status="ok" if key in typed else value, counted_rows=n,
                                   reference_rows=expected_rows,
                                   bag="unchecked" if key not in typed else "match" if key in matched else "mismatch")
    require(len(attempts) == len(typed) + sum(incomplete.values())
            and len(typed) == len(matched) + len(unreferenced) + len(mismatches), "scoring partition")

    def coverage(records):
        return dict(**total([a.rows for a in records.values()]), clock_ns=quantiles(a.clock_ns for a in records.values()),
                    cases_sha256=digest(encoded(list(records))))

    return dict(attempts=len(attempts), assigned_wall_ns=sum(a.wall_ns for a in attempts),
                typed=coverage(typed), matched=coverage(matched), incomplete=incomplete,
                matched_by_source={name: total(entries) for name, entries in matches.items()},
                mismatches=mismatches, no_reference=unreferenced,
                count_only=dict(by_status={name: total(values) for name, values in count_only.items()},
                                agree=count_agreements, disagree=count_disputes, no_reference=total(unscored_counts)),
                challenges=challenges)


def report(root, raw, answers):
    lookup, identity = references(answers)
    logs = {name: dict(run=info, **score(attempts, lookup, identity)) for name, info, attempts in runs(root, raw)}
    return dict(format="wdbench-full-rescore-v1", references=identity, logs=logs)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--answers", type=Path, default=rescore.RESULTS / "wdbench-hdt-tail/answers.json")
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--large", type=Path, help="raw deployment tree containing crj and/or wd1")
    source.add_argument("--published", type=Path, default=rescore.RESULTS / "crj-corpus",
                        help="published full logs, including optional wdrel-* subdirectories")
    args = parser.parse_args()
    result = report(args.large or args.published, args.large is not None, args.answers)
    print(json.dumps(result, indent=2, sort_keys=True))
    return int(any(v["mismatches"] or v["count_only"]["disagree"] or v["incomplete"].get("invalid_answer")
                   for v in result["logs"].values()))


if __name__ == "__main__":
    raise SystemExit(main())
