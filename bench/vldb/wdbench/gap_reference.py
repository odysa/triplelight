"""Export identified mapped-graph answers for run.py without changing any historical score."""

import argparse
from pathlib import Path

from . import gap_audit
from docs.vldb import rescore, rescore_full
from docs.vldb.output_limits import subject_union
from audit_pack import SUPPORT, encoded, parse, require, same
from factor_scope import MANIFEST, pinned
from owned_protocol import anchor_inputs
from prepare import digest, manifest
import run

REGISTRATION = "b532ec34fb944fe8141f526c3517a3237729bd7fc813aa2f2dd957c14ebe75fb"


def build(source, isolated=False):
    cases = pinned(source)
    schedule = manifest(cases, "full")
    require(digest(encoded(schedule)) == MANIFEST == SUPPORT["full_manifest_sha256"], "wrong query schedule")
    graph = run.graph(False)
    receipt = dict(schedule, **graph, expected_triples=run.TRIPLES)
    graph["hdt_sha256"] = graph.pop("source_hdt_sha256")
    graph.update(expected_triples=run.TRIPLES)
    folder = rescore.RESULTS / "wdbench-hdt-tail"
    raw = (folder / "registration.json").read_bytes()
    require(digest(raw) == REGISTRATION, "changed HDT registration")
    registration = parse(raw)
    require(all(registration[k] == v for k, v in graph.items()), "different mapped graph")
    require(all(registration[k] == schedule[k] for k in ("source_commit", "source_sha256")), "different queries")
    for cohort in (registration, anchor_inputs()[0]):
        require(
            all(schedule["query_sha256"][k] == sha for k, sha in cohort["query_sha256"].items()),
            "different reference query",
        )
    ordinary, identity = rescore_full.references(folder / "answers.json")
    empty = gap_audit.empty_oracle(cases, ordinary, subject_union.register())
    gap_audit.verify_diagonal(source, empty["additions"])
    answers = {k: bag for k, (_, bag) in ordinary.items()} | empty["additions"]
    sources = {k: tag for k, (tag, _) in ordinary.items()} | {k: "derived_empty" for k in empty["additions"]}
    provenance = {k: v for k, v in identity.items() if k.endswith("_sha256")}
    provenance.update(
        manifest=MANIFEST,
        diagonal=gap_audit.DIAGONAL,
        subject=subject_union.RECEIPT,
        supplement_registration=REGISTRATION,
    )
    document = dict(
        schedule,
        **graph,
        format="wdbench-combined-v1",
        provenance=provenance,
        source_by_case=sources,
        answers=answers,
    )
    if isolated:
        blank = identity["blank_526"]
        require(blank["blank_nodes"] == blank["blank_cells"] == 1, "not a unique isolated blank")
        document["blank_node_check"] = receipt["blank_node_check"] = run.ISOLATED_BNODES
        answers[rescore_full.BLANK] = [blank["rows"], blank["normalized_bag_sha256"]]
        sources[rescore_full.BLANK] = "single_blank_normalized"
    require(answers.keys() == sources.keys() <= schedule["query_sha256"].keys(), "unknown answer")
    return document, receipt


def export(source, output, isolated=False):
    document, receipt = build(source, isolated)
    with output.open("xb") as stream:
        stream.write(encoded(document))
    accepted = run.reference(output, receipt)
    require(not receipt["cross_variant"] and same(accepted, document["answers"]), "runner rejected reference")
    return len(accepted), receipt["reference_sha256"]


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("source", type=Path)
    cli.add_argument("output", type=Path)
    cli.add_argument("--isolated-bnodes", action="store_true", help="must match the runner option")
    args = cli.parse_args()
    print(*export(args.source, args.output, args.isolated_bnodes))
