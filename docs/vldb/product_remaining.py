"""Calibrate the three guarded cases left open by the original 330/333 check."""

import argparse
from collections import Counter
from pathlib import Path

from . import guarded_capture, guarded_scope, guarded_score, product_reference, product_review
from factor_compressed_receipts import read
from factor_compressed_trials import order
from factor_diagnostic import encoded, write
from factor_scope import digest, require

OUT = Path(__file__).resolve().parents[2] / "bench/results/wd-product-reference"
EARLIER = "95bda11ccd82e7109dce8989ca189aec67d11ab04a34a9418e8eebddeb59f642"


def pending(checkout, historical):
    jobs = list(guarded_scope.requests(checkout))
    require(len(jobs) == 106 and len({j.key for j in jobs}) == len(jobs))
    remaining = [j for j in jobs if j.key not in historical]
    require(len(remaining) == 3 and all(not j.exact for j in remaining))
    return jobs, remaining


def registration(checkout):
    frozen, prior = product_reference.freeze(checkout)
    require(digest(encoded(frozen)) == product_review.PIN)
    previous = OUT / "checks.json"
    require(digest(previous.read_bytes()) == EARLIER)
    record = read(previous)
    summary = record["panels"]["guarded"]["all"]
    require(summary["outcomes"] == {"direct": {"match": 101, "storage_error": 2, "unverified": 3},
                                    "guarded": {"match": 103, "unverified": 3}})
    jobs, remaining = pending(checkout, prior)
    assignments = [(i, item.key, digest(item.query), mode) for i, (_, mode, item)
                   in enumerate(order(jobs, guarded_capture.MODES)) if item in remaining]
    require(len(assignments) == len({(k, m) for _, k, _, m in assignments}) == 6)
    return dict(earlier=EARLIER, panel=product_review.PIN, previous_confirmed=330, assigned=333,
                remaining=3, attempts=6, schedule=digest(encoded(assignments)),
                labels=digest(encoded([j.key for j in remaining])), original=record["panels"]["guarded"]["receipts"])


def reconcile(pending_keys, evidence):
    """Accept independent complete sizes only. Conflicting sources receive no credit."""
    keys = list(pending_keys)
    require(len(keys) == len(set(keys)))
    rows, coverage, disagreements = {}, Counter(), 0
    for key in keys:
        cells = [(label, source[key]) for label, source in evidence.items() if key in source]
        require(all(type(v) is int and v >= 0 for _, v in cells))
        if len({value for _, value in cells}) > 1:
            coverage["conflict"] += 1
            disagreements += 1
        elif cells:
            rows[key] = cells[0][1]
            coverage["+".join(label for label, _ in cells)] += 1
        else:
            coverage["unresolved"] += 1
    return rows, coverage, disagreements


def validate(records, jobs, previous):
    require(digest(encoded(list(records.values()))) == previous["receipts"])
    require(len(records) == len(jobs) * len(guarded_capture.MODES))
    require(set(records) == {(j.query, mode) for j in jobs for mode in guarded_capture.MODES})


def recheck(args, headers, sources):
    # Always replay the original 666 attempts before adding any independent
    # size. A changed earlier receipt invalidates this entire companion.
    previous = product_review.review(args)
    require(digest(encoded(previous)) == EARLIER and encoded(previous) == (OUT / "checks.json").read_bytes())
    plan = registration(args.checkout)
    require(encoded(plan) == (OUT / "remaining.json").read_bytes())
    _, historical = product_reference.freeze(args.checkout)
    jobs, unresolved = pending(args.checkout, historical)
    require(headers.keys() == sources.keys())
    extra, coverage, conflicts = reconcile((job.key for job in unresolved), sources)
    records = {}
    for i, (_, mode, item) in enumerate(order(jobs, guarded_capture.MODES)):
        path = args.guarded / f"{i:03}"
        records[item.query, mode] = guarded_score.score(path, read(path.with_suffix(".json")), item, mode)
    guarded = previous["panels"]["guarded"]
    validate(records, jobs, guarded)
    original = product_review.paired(jobs, records, guarded_capture.MODES, historical)
    require(encoded(original) == encoded(guarded["all"]))
    supplement = product_review.paired(unresolved, records, guarded_capture.MODES, extra)
    updated = product_review.paired(jobs, records, guarded_capture.MODES, historical | extra)
    before = previous["panels"]["terminal"]["all"]["outcomes"]["wide"]["match"]
    require(before == 227)
    return dict(registration=digest(encoded(plan)), original=EARLIER, sources=headers,
                previous_confirmed=330, assigned=333, confirmed=before + updated["outcomes"]["guarded"]["match"],
                conflicts=conflicts, selection=coverage, references=digest(encoded(sorted(extra.items()))),
                exact_widths=Counter(product_reference.band(v) for v in extra.values()),
                prior_pairs=original, supplementary_pairs=supplement, combined_pairs=updated)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkout", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    write(args.output, registration(args.checkout))
