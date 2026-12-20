#!/usr/bin/env python3
"""Reproduce the sweep refusal audit using private query sources and local stored-order probes."""
import argparse
from pathlib import Path

import corpus_memory as report
import corpus_memory_bound as bounds
from corpus_memory_index import opened
from corpus_memory_shapes import mandatory
from corpus_pack import digest, encoded, publish, require, wd
import prepare


def pack(folder, source, db):
    results, digests = report.sweeps(folder)
    selected = set(report.selected(results))
    checked = report.controls(results)
    cases = prepare.cases(source, "full")
    identity = digest(encoded(prepare.manifest(cases, "full")))
    require(identity == wd.SUPPORT["full_manifest_sha256"], "query manifest")
    proofs, controls = {}, {}
    for case in cases:
        key = case.key
        if key not in selected and key not in checked:
            continue
        choices, optional, shape, topology = mandatory(case, db.resolve)
        shape["components"] = len(bounds.partition(topology))
        static = bounds.centers(db, choices, optional, shape["paths"], 0)
        if key in checked:
            controls[key] = static
        if key in selected:
            bounded = bounds.centers(db, choices, optional, shape["paths"])
            proofs[key] = dict(shape=shape, static=static, bounded=bounded)
        if key == report.MOTIF:
            motif = bounds.triangle(db, choices[0])
    result = dict(format="crj-memory-prefix-v1", sweeps=digests, source_manifest_sha256=identity,
                  calls=dict(db.calls), private_transcript_sha256=db.transcript.hexdigest(),
                  controls=controls, proofs=proofs, motif=motif)
    report.analyze(folder, result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="published CRJ corpus directory")
    parser.add_argument("source", type=Path, help="private WDBench checkout")
    parser.add_argument("store", type=Path, help="read-only four-order derived snapshot")
    parser.add_argument("probe", type=Path, help="crj_memory_probe example")
    args = parser.parse_args()
    with opened(args.probe, args.store, wd.STORE) as db:
        evidence = pack(args.folder, args.source, db)
    target = args.folder / "memory"
    target.mkdir(exist_ok=True)
    publish(target, "proofs", evidence)


if __name__ == "__main__":
    main()
