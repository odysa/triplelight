"""Conditional arithmetic on 376 reader anchors. This never executes the projected consumers."""

import argparse
from collections import Counter
from dataclasses import asdict
from pathlib import Path

from factor_compressed_receipts import confirmed, read
from factor_compressed_trials import TIERS, requests
from factor_diagnostic import encoded, write
from factor_filter_trials import PRIMARY, SPLIT
from factor_filter_verified import collect_controls
from factor_scope import digest, require
from factor_shift import BASELINE, BASIS, CONSUMERS, Forecast, estimate
from factor_shift_verified import calibration, cells


def translate(origin, scalar, ordered):
    projected = estimate(origin, scalar, ordered)
    if projected.state != "predicted":
        return projected
    # An unchanged ordered suffix is a necessary diagnostic for using the
    # older scalar delta. A passing test cannot establish other consumers.
    a, b = origin["logical"], ordered["logical"]
    for key in a.keys() - {"seeks", "counts", "base_probes"}:
        if a[key] != b[key]:
            return Forecast("suffix_changed")
    for ledger in (a, b):
        require(ledger["seeks"] + ledger["counts"] >= ledger["base_probes"])
    if a["seeks"] + a["counts"] - a["base_probes"] != b["seeks"] + b["counts"] - b["base_probes"]:
        return Forecast("suffix_changed")
    return projected


def totals(jobs, control, anchors, route):
    state = Counter()
    measured, conditional = Counter(), Counter()
    for job in jobs:
        source = anchors[job, route]
        if confirmed(source):
            measured.update(complete=1, seeks=source["logical"]["seeks"], counts=source["logical"]["counts"])
        estimates = {name: translate(control[job, BASELINE], control[job, f"{name}/scalar"], source)
                     for name in CONSUMERS}
        for item in estimates.values():
            state[item.state] += 1
        if any(v.state != "predicted" for v in estimates.values()):
            continue
        conditional["eligible_anchors"] += 1
        conditional["ordered_anchor"] += source["logical"]["counts"] + source["logical"]["seeks"]
        for name, result in estimates.items():
            conditional[name] += result.counts + result.seeks
    require(sum(state.values()) == len(CONSUMERS) * len(jobs))
    return dict(assignments=len(jobs), observed_ordered=measured, scenarios=state, conditional_probes=conditional)


def project(jobs, basis, anchors, modes):
    return {mode: totals(jobs, basis, anchors, mode) for mode in modes}


def counterfactual(jobs, basis_folder, commitment, folder, comparison, split):
    basis = cells(basis_folder, jobs, BASIS)
    _, identity = calibration(jobs, basis)
    require(identity == read(commitment))
    anchors, proof = collect_controls(folder, jobs, split)
    latest = read(comparison)
    require({k: latest[k] for k in proof} == proof)
    modes = tuple(SPLIT if split else PRIMARY)
    certificate = []
    for job in jobs:
        for mode in modes:
            for name in CONSUMERS:
                result = translate(basis[job, BASELINE], basis[job, f"{name}/scalar"], anchors[job, mode])
                certificate.append((digest(job.query), mode, name, asdict(result)))
    require(len(certificate) == 3 * len(anchors))
    groups = {t: project([j for j in jobs if j.tier == t], basis, anchors, modes) for t in TIERS}
    return dict(measured_anchors=len(anchors), unmeasured_scenarios=len(certificate),
                hypothesis=digest(encoded(certificate)), controls=digest(commitment.read_bytes()),
                comparison=digest(comparison.read_bytes()), all=project(jobs, basis, anchors, modes), tiers=groups)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("queries", "receipts", "basis", "commitment", "folder", "comparison", "output"):
        parser.add_argument(name, type=Path)
    parser.add_argument("--split", action="store_true")
    args = parser.parse_args()
    cases = list(requests(args.queries, args.receipts))
    result = counterfactual(cases, args.basis, args.commitment, args.folder, args.comparison, args.split)
    write(args.output, result)
