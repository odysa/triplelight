"""Pair independent coefficient masks with frozen worker receipts, including unsuccessful attempts."""

import argparse
from collections import Counter
from pathlib import Path

from . import assignments, branch_scan, diagnosis, selection
from ..wildcard import experiment
from factor_compressed_receipts import read
from factor_diagnostic import encoded, write
from factor_scope import digest, require


def judge(row, reference):
    if reference.status != "complete":
        return "reference_" + reference.status
    if row.get("number") is None:
        return "native_unavailable"
    if row["number"] != reference.count:
        return "different_number"
    if row.get("selection") != "accepted" or "coefficients" not in row:
        return "number"
    if row["coefficients"] != digest(encoded(reference.coefficients)):
        return "different_coefficients"
    if row["support"] not in {"at_floor", "above_floor"}:
        return "different_projection"
    return "number_and_coefficients"


def join(checkout, marginals, measured, schedule, hdt):
    batch = selection.roster(checkout, marginals)
    require(branch_scan.PLAN.read_bytes() == encoded(branch_scan.registration(*batch)))
    report, answers = branch_scan.reconcile(hdt, *batch)
    checked = branch_scan.certified(report, answers)
    selected, _, refs, tails = batch
    phases = {j.key: j.stage for j in selected}
    groups = assignments.jobs(checkout)
    require((diagnosis.RESULTS / "registration.json").read_bytes() == encoded(assignments.registration(groups)))
    plan = assignments.lock(groups, read(schedule)["worker"])
    require(schedule.read_bytes() == encoded(plan))
    singles = {j.key: j for j in experiment.jobs(checkout)}
    manifest, rows = diagnosis.replay(measured, plan, groups, refs, tails, singles)
    bucket = {}
    evidence = []
    for (job, mode), row in rows.items():
        stage = phases.get(job.key, "outside")
        assessment = "outside" if stage == "outside" else judge(row, answers[job.key])
        group = bucket.setdefault(stage, {}).setdefault(mode, dict(assigned=0, verdicts=Counter(), outcomes=Counter()))
        group["assigned"] += 1
        group["verdicts"][assessment] += 1
        group["outcomes"][row["status"]] += 1
        evidence.append((job.key, mode, row, stage, assessment))
    require(len(evidence) == 146 and sum(g["assigned"] for g in bucket["outside"].values()) == 72)
    return dict(attempts=len(evidence), independent=len(checked), worker=manifest["worker"],
                reference=digest(encoded(report)), schedule=digest(encoded(plan)), groups=bucket,
                signed=digest(encoded(evidence)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("checkout", "marginals", "measured", "schedule", "hdt", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    write(args.output, join(args.checkout, args.marginals, args.measured, args.schedule, args.hdt))
