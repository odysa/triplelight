"""Add direct HDT joins and the later extended attempts as separately checked increments."""

import argparse
from pathlib import Path

from ..cardinality import calibration, java, plan
from ..cardinality.capture import canonical
from . import output_extension as update, subject_union
from audit_pack import require
from factor_diagnostic import encoded, write
from prepare import digest

SUBJECT = "fa7dbefcf743fcba75965ac2445819429d071f115de6a9ece08b9252bc99b202"
CONTROL = "adedfced6c13be89a93fa6f71365d76c8b59535bb416574bd486b120436ed8b9"
PRIMARY = "9570c0f90ddacdecc7567ccdf601843c07afdf66bc208ca4bafbc554e70737d3"
AUGMENTED = "47bc882dc484f8f58063d2eabf3bfe3644cf95a925956a2d60a72cf12762739d"


def register():
    raw = (java.EVIDENCE / "calibration.json").read_bytes()
    report, _, _ = calibration.verify(java.EVIDENCE)
    require(digest(raw) == CONTROL and raw == encoded(report), "changed order-only calibration")
    primary = calibration.counts(java.EVIDENCE)
    augmented = calibration.counts(java.EVIDENCE, include_diagnostic=True)
    require(len(primary) == 1192 and digest(canonical(primary)) == PRIMARY, "different direct primary")
    require(len(augmented) == 1194 and digest(canonical(augmented)) == AUGMENTED, "different direct supplement")
    require(report["control"] not in augmented, "reordered control was promoted")
    return primary, augmented


def increment(domain, earlier, all_counts):
    """Keep previously missed assignments in scope and validate every overlapping answer."""
    require(len(domain) == len(set(domain)) and earlier.keys() <= all_counts.keys() <= set(domain),
            "unrelated count scopes")
    require(all(type(n) is int and n >= 0 for n in all_counts.values()), "invalid exact length")
    require(all(all_counts[key] == n for key, n in earlier.items()), "changed earlier exact length")
    missing = [k for k in domain if k not in earlier]
    return missing, {k: all_counts[k] for k in missing if k in all_counts}


def promote(checkout, *, diagnostic=False):
    sources, lower = subject_union.promote(checkout)
    widths = update.layout(checkout)
    require(digest(encoded(update.summarize(sources, lower, widths))) == SUBJECT, "different subject stage")
    primary, augmented = register()
    domain, accepted = increment(plan.DIRECT, sources.batches["subject"], primary)
    next_stage = update.append(sources, lower, "calibrated", domain, accepted, SUBJECT,
                               dict(control=CONTROL, answers=PRIMARY, diagnostic=False))
    if diagnostic:
        prior = digest(encoded(update.summarize(next_stage, lower, widths)))
        domain, accepted = increment(plan.DIRECT, primary, augmented)
        next_stage = update.append(next_stage, lower, "extended", domain, accepted, prior,
                                   dict(control=CONTROL, answers=AUGMENTED, diagnostic=True))
    return next_stage, lower


def summarize(checkout, *, diagnostic=False):
    sources, lower = promote(checkout, diagnostic=diagnostic)
    return update.summarize(sources, lower, update.layout(checkout))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkout", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--diagnostic", action="store_true")
    args = parser.parse_args()
    write(args.output, summarize(args.checkout, diagnostic=args.diagnostic))
