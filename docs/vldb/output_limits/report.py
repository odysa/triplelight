"""Reconcile four original full runs with independent answer-size floors, keeping delivery and execution separate."""

import argparse
from collections import Counter
from pathlib import Path

from .. import rescore, rescore_full
from ..full_logs import crj_run
from . import columns, costs, reference
from audit_pack import parse, require
from bench.vldb.crj import unary_factors
from factor_diagnostic import write
from factor_scope import pinned
from prepare import digest


def controls(proofs, bags):
    """Two existing path controls isolate a saved execution from a delivery barrier."""
    path, identity = unary_factors.earlier()
    meta = parse(path.read_bytes().splitlines()[0])
    require(meta["revision"] == "407d531f657b768fb696d8e4075e2d76d00027ec", "control worker revision")
    require(meta["limits"]["standard"] == [costs.ROWS, costs.JSON], "control limits")
    keys = [rescore_full.WEIGHTED, rescore_full.BLANK]
    require(bags[keys[0]][1] == meta["answers"][keys[0]], "ordinary bag control")
    require(all(proofs[k].exact == meta["answers"][k][0] for k in keys), "control count dispute")
    records = unary_factors.verify(path)
    peaks = unary_factors.COLUMNS.index("peak_reserved_bytes")
    trials = {}
    for key in keys:
        for row in records:
            if row["case"] != key:
                continue
            require(row["budget_mib"] << 20 == costs.BUFFER, "control memory changed")
            arm = "/".join((key, row["limits"], row["arm"]))
            cell = trials.setdefault(arm, dict(status=Counter(), peak_reserved_bytes=[]))
            cell["status"][row["status"]] += 1
            cell["peak_reserved_bytes"].append(row["ledger"][peaks])
    return dict(sha256=identity, revision=meta["revision"], panel=len(records), contrasts=trials)


def historical(widths, proofs, bags):
    groups = {}
    for tag, released in rescore.logs():
        metadata, attempts = crj_run(rescore.RESULTS / f"crj-corpus/{tag}.json.gz", tag, False)
        require([(r.case, r.outcome) for r in attempts] == list(released.items()), "changed outcomes")
        partition = costs.panel(attempts, widths, proofs, bags)
        require(len(attempts) == 2658, "full denominator")
        groups[tag] = dict(run=metadata, **partition,
                           controls={r.case: costs.outcome(r) for r in attempts if r.case in rescore.EXTRAS})
    require(len(groups) == 4, "full Table 4 jobs")
    return groups


def summarize(cases, bags, batches, thresholds, sources):
    widths = {key: costs.width(shape) for key, shape in columns.frozen(cases).items()}
    proofs, overlap = reference.reconcile(list(widths), batches, thresholds)
    floor = costs.exposures(widths, widths, proofs)
    families = {cat: costs.exposures([q.key for q in cases if q.category == cat], widths, proofs)
                for cat in sorted({q.category for q in cases})}
    require(sum(f["assigned"] for f in families.values()) == floor["assigned"], "family partition")
    require(sum(f["delivery_excluded"] for f in families.values()) == floor["delivery_excluded"], "family prices")
    caps = costs.cap_grid(widths, proofs)
    baseline, = (x for x in caps if (x["max_rows"], x["max_bytes"]) == (costs.ROWS, costs.JSON))
    require(baseline["upper_bound"] == floor["upper_bound"], "cap grid disagrees")
    blanks = set(batches["jena_blank"]) | {rescore_full.BLANK}
    return dict(format="wd-output-limits-v1", syntax=digest(columns.SYNTAX.read_bytes()),
                limits=dict(rows=costs.ROWS, bytes=costs.JSON, buffer=costs.BUFFER),
                sources=sources, agreement=overlap, corpus=floor, families=families, caps=caps,
                comparison=costs.comparison(widths, proofs, blanks),
                logs=historical(widths, proofs, bags), controls=controls(proofs, bags))


def inputs(checkout, archive=None):
    cases = pinned(checkout)
    bags, batches, lower, sources = reference.base(cases)
    if archive is not None:
        batches["optional"] = reference.optional(cases, checkout, archive)
        sources["optional_sha256"] = digest(reference.SUMMARY.read_bytes())
    return cases, bags, batches, lower, sources


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkout", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--optional", type=Path, help="private independent OPTIONAL HDT capture")
    args = parser.parse_args()
    write(args.output, summarize(*inputs(args.checkout, args.optional)))


if __name__ == "__main__":
    main()
