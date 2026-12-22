"""Add the separately checked subject-scan HDT sizes after the frozen branch-witness comparison."""

import argparse
from pathlib import Path

from ..cardinality import checked, java, plan, screen
from . import output_extension as update
from audit_pack import require
from factor_diagnostic import write
from factor_scope import MANIFEST, digest

RECEIPT = "95619ab19207c8c417af3204b0a7f3e39b6fa75340a3cb876f8160ff13397598"


def register():
    envelope = java.EVIDENCE / "capture.json"
    require(digest(envelope.read_bytes()) == RECEIPT, "different direct numeric capture")
    answers = checked.subject_counts(java.EVIDENCE)
    require(len(answers) == 1148, "different subject scan")
    require(screen.conflicts(screen.inspect(java.EVIDENCE)) and checked.blocked(checked.reconcile(java.EVIDENCE)[0]),
            "this assessment preserves both earlier strict refusals")
    require(digest(envelope.read_bytes()) == RECEIPT, "capture changed after screening")
    return answers


def promote(checkout):
    sources, lower = update.initial(checkout)
    require(list(plan.ORDER) == sources.keys and plan.DIRECT == [
        k for k in sources.keys if k.split("/")[0] in plan.FAMILIES
    ], "changed direct assignments")
    receipt = dict(checkout=MANIFEST, capture=RECEIPT, subject_controls=6, strict_refusals=2)
    extended = update.append(sources, lower, "subject", plan.DIRECT, register(), update.INJECTION, receipt)
    return extended, lower


def summarize(checkout):
    extended, lower = promote(checkout)
    return update.summarize(extended, lower, update.layout(checkout))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkout", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    write(args.output, summarize(args.checkout))
