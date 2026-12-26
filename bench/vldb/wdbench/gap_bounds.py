"""Check new row exclusions against the complete dependent-OPTIONAL ledger."""

import argparse
from collections import Counter
from dataclasses import replace
import json
from pathlib import Path

from . import gap_audit
from docs.vldb.injection import bounds, transfer
from docs.vldb.output_limits import archived, identity_report, output_extension as output, union, wildcard_union
from docs.vldb.output_limits.costs import ROWS
from audit_pack import require
from factor_diagnostic import encoded
from prepare import digest


def injections(queries, proofs):
    """Use one exact, independently sized source. Never chain inferred floors or use native counts."""
    exact = {k: p.exact for k, p in proofs.items() if p.exact is not None and p.exact > ROWS}
    # Disable graph-wide axiom sources. Only a measured query may supply a witness.
    index = transfer.Index(queries, exact, dict(expected_subjects=0, expected_triples=0))
    additions = {}
    for key, branches in queries.items():
        if proofs[key].floor() is not None:
            continue
        # A single verified branch suffices. Each source witness extends
        # to a distinct target witness, even if the projection hides a slot.
        choices = (p for b in branches for p in index.witnesses(b, key, optional=True) if p.lower > ROWS)
        proof = max(choices, key=lambda p: p.lower, default=None)
        if proof:
            (source,) = proof.labels
            require(source != key and exact[source] == proof.lower, "unverified source bound")
            additions[key] = dict(source=source, lower=proof.lower)
    return additions


def with_snapshot(sources, bounds_by_key):
    """Add only nonoverlapping physical lower bounds. Never promote them to independent evidence."""
    proofs, labels = output.known(sources)
    extra = {}
    for key, floor in bounds_by_key.items():
        require(type(floor) is int and floor > ROWS and key in proofs, "invalid physical threshold")
        proof = proofs[key]
        witness = sources.probes.get(key)
        require(proof.exact is None or proof.exact >= floor, "snapshot exceeds independent count")
        require(not witness or not witness.exact or witness.lower >= floor, "snapshot exceeds exact probe")
        if labels[key] == "unresolved":
            extra[key] = archived.Witness(floor, False, "refusal")
    # All additions below are prior joint memory refusals.
    return replace(sources, probes=sources.probes | extra), list(extra)


def replay(source, wildcard):
    prior, floors, evidence = wildcard_union.promote(source, wildcard)
    baseline = output.summarize(prior, floors, output.layout(source))
    require(
        digest(encoded(dict(evidence, cumulative=baseline))) == gap_audit.CUMULATIVE, "changed cumulative ledger"
    )
    proofs, labels = output.known(prior)
    queries, _ = bounds.corpus(source)
    require(list(queries) == prior.keys, "different assignment order")
    derived = injections(queries, proofs)
    claims = {k: item["lower"] for k, item in derived.items()}
    updated = identity_report.add(prior, claims, {}, name="later_injections")
    _, _, panel = gap_audit.packed_panel()
    physical = {k: row["at_least"] for k, row in panel["cases"].items() if "at_least" in row}
    final, extra = with_snapshot(updated, physical)
    states = gap_audit.schedules(None)
    require(all(set(states[k]) == {"unsupported/memory_limit"} for k in extra), "changed packed refusal group")
    checked = union.summarize(final)
    require(not any(v["disputes"] for v in checked["attempts"].values()), "historical count dispute")
    return dict(
        format="wdbench-gap-bounds-v1",
        cumulative=gap_audit.CUMULATIVE,
        matrix=gap_audit.MATRIX,
        independent_additions=derived,
        prior=Counter(labels[k] for k in derived),
        packed_exclusions=len(physical),
        snapshot_additions={k: physical[k] for k in extra},
        before=baseline["corpus"],
        after=checked["corpus"],
        families=checked["families"],
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="pinned WDBench checkout")
    parser.add_argument("wildcard", type=Path, help="retained aggregate scan.out and capture.json")
    args = parser.parse_args()
    print(json.dumps(replay(args.source, args.wildcard), indent=2, sort_keys=True))
