"""Separate independent row exclusions, snapshot arithmetic and unverified worker counts on identical assignments."""

import argparse
from collections import Counter, defaultdict
from pathlib import Path

from .. import rescore
from ..full_logs import crj_run
from . import archived, costs, reference
from audit_pack import require
from factor_diagnostic import encoded, write
from prepare import digest


def ruled_out(proof):
    return proof.floor() is not None and proof.floor() > costs.ROWS


def relation(proof, witness):
    if proof.kind() == "conflict":
        return "conflict"
    if witness is None:
        return "no_probe"
    if proof.exact is not None:
        return "consistent" if witness.consistent(proof.exact) else "conflict"
    if proof.threshold:
        if witness.exact and witness.lower <= costs.ROWS:
            return "conflict"
        return "both_over" if witness.lower > costs.ROWS else "threshold_only"
    return "probe_only"


def partitions(sources, proofs):
    """Allocate one primary reason per query. Conflicting witnesses get no credit."""
    alignment = defaultdict(Counter)
    labels, disallowed = {}, set()
    for key, current in proofs.items():
        witness = sources.probes.get(key)
        state = relation(current, witness)
        if witness:
            alignment[witness.method][state] += 1
        if state == "conflict":
            label = "conflict"
        elif ruled_out(current):
            label = "prior" if ruled_out(sources.baseline[key]) else "independent_update"
        elif witness and witness.lower > costs.ROWS:
            label = witness.method
        elif key in sources.blanks:
            label = "blank"
        elif current.exact is not None:
            label = "within_rows"
        else:
            label = "unresolved"
        if state != "conflict" and key in sources.blanks and current.exact is not None:
            disallowed.add(key)
        labels[key] = label
    return labels, alignment, disallowed


def coverage(labels, blanks):
    counts = Counter(labels.values())
    total = sum(counts.values())
    independent = counts["prior"] + counts["independent_update"]
    snapshot = independent + counts["refusal"] + counts["control"]
    blank_only = {k for k in blanks if labels[k] == "blank"}
    require(len(blank_only) == counts["blank"], "blank without independent witness")
    additional = sum(labels[k] not in {"prior", "independent_update"} for k in blanks)
    return dict(assigned=total, reasons=counts, independent_excluded=independent,
                independent_delivery_ceiling=total - independent, independent_comparison_ceiling=total - independent - additional,
                combined_excluded=snapshot, combined_delivery_ceiling=total - snapshot,
                combined_comparison_ceiling=total - snapshot - len(blank_only))


def prices(attempts, labels, proofs, probes):
    require([r.case for r in attempts] == list(labels), "different assignments or order")
    by_status, wall = defaultdict(Counter), defaultdict(Counter)
    unconfirmed, native, disputes = Counter(), Counter(), Counter()
    for row in attempts:
        key, n, status = row.case, row.rows, costs.outcome(row)
        reason = labels[key]
        by_status[status][reason] += 1
        wall[status][reason] += row.wall_ns
        native[proofs[key].native(n)] += 1
        if n is None:
            continue
        if key in probes and not probes[key].consistent(n):
            disputes["probe"] += 1
        if reason == "unresolved":
            unconfirmed["available"] += 1
            unconfirmed["above_cap"] += int(n > costs.ROWS)
    require(sum(sum(x.values()) for x in by_status.values()) == len(labels), "status partition")
    require(sum(sum(x.values()) for x in wall.values()) == sum(r.wall_ns for r in attempts), "clock partition")
    return dict(assigned=len(attempts), statuses=by_status, wall_ns=wall, native=native,
                unconfirmed=unconfirmed, disputes=disputes)


def summarize(sources):
    proofs, agreement = reference.reconcile(sources.keys, sources.batches, sources.thresholds,
                                           threshold_name="independent_threshold")
    labels, alignment, blanks = partitions(sources, proofs)
    families = defaultdict(Counter)
    for key, reason in labels.items():
        families[key.split("/")[0]][reason] += 1
    primary = coverage(labels, blanks)
    jobs = {}
    for tag, original in rescore.logs():
        run, attempts = crj_run(archived.PACKS / f"{tag}.json.gz", tag, False)
        require([(r.case, r.outcome) for r in attempts] == list(original.items()), "different original outcomes")
        jobs[tag] = dict(archive_sha256=run["archive_sha256"], **prices(attempts, labels, proofs, sources.probes))
    require(len(jobs) == 4, "full workers")
    return dict(format="wd-output-union-v1", evidence=sources.evidence, agreement=agreement, alignment=alignment,
                classifications=digest(encoded(list(labels.items()))), row_limit=costs.ROWS,
                corpus=primary, families=families, attempts=jobs)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkout", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    write(args.output, summarize(archived.inputs(args.checkout)))
