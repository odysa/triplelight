#!/usr/bin/env python3
"""Redacted row-cap triage. Reconcile every joint memory refusal with the frozen sweeps."""
import argparse
from collections import Counter
import gzip
from pathlib import Path
import sys

import corpus
import corpus_memory_bound as bounds
from corpus_order import Sweep
from corpus_pack import RESULTS, digest, encoded, parse, pinned, require, sha, uint, wd

IDS = "full-crj1-ids-meeting"
HTTP = "full-crj1-http-meeting"
TAGS = [IDS, HTTP, corpus.BASE.format("ids"), corpus.BASE.format("http"), corpus.OBSERVER]
TRIPLES = wd.SUPPORT["expected_triples"]
CAP = wd.LIMITS["max_rows"]
MOTIF = "multiple_bgps/273"
REFERENCE = {
    "crj-support/independent": "88c1476dbe1df6f7b3786a37d8540070608d1e87a915397a373e4238b93c2784",
    "crj-bridge/independent": "3ffe493deaa798b1f04fea6451683a033fa8c2c8884cf2d9c4ab643bbfe21999",
    "crj-closed/independent": "88c657f9d046f9b74c48a0ea44fef2884f739571d0af2effab9ec7fb03870c47",
    "crj-closed/oversize-hdt": "0dc60bdc40bcc7704da14c91b6785f44336c76ad2f3dbdc20115e29863e0d9d5",
    "crj-open/independent-700k": "2885df75ddcc4a271fcd5abd2d78513030f6adbf8390bf0ccb34ba8eea8fce0d",
}


def references():
    refs = {}
    for tag, expected in REFERENCE.items():
        data = pinned(RESULTS / (tag + ".json"), expected)
        require(data["hdt_sha256"] == wd.SUPPORT["hdt_sha256"]
                and data["mapping_sha256"] == wd.SUPPORT["mapping_sha256"], "different graph")
        if tag.endswith("oversize-hdt"):
            c = data["counts"]
            domain = c["subjects"] + c["objects"] - c["shared"]
            require(domain == c["domain"] and c["subjects"] == wd.SUPPORT["expected_subjects"],
                    "different graph domain")
            for key, count in data["rows"].items():
                refs[key] = dict(rows=count, kind="count")
        elif tag.startswith("crj-open"):
            for key, desc in data["answers"].items():
                blanks = desc.get("bag", {}).get("blank_nodes", 0)
                refs[key] = dict(rows=desc["rows"], kind="blank_nodes" if blanks else "count")
        else:
            for key, (count, fingerprint) in data["answers"].items():
                require(uint(count) and sha(fingerprint), "untyped reference")
                refs[key] = dict(rows=count, kind="typed")
    return domain, refs


def sweeps(folder):
    runs, digests = corpus.load(folder)
    corpus.schedule(runs)
    results = {tag: Sweep(runs[tag]) for tag in TAGS}
    require(all(runs[tag]["evidence"]["base_sha256"] == wd.STORE for tag in TAGS), "unexpected graph")
    return results, {tag: digests[tag] for tag in TAGS}


def selected(results):
    return [k for k in results[IDS].keys
            if results[IDS].states[k] == results[HTTP].states[k] == "memory_limit"]


def controls(results):
    arm = results[IDS]
    return {k: rows for k, rows in zip(arm.keys, arm.counts["row_counts"], strict=True)
            if rows is not None and k.partition("/")[0] in {"multiple_bgps", "single_bgps"}}


def check_factors(proof, n):
    require(proof.keys() == {"factors", "exact"} and type(proof["exact"]) is bool
            and isinstance(proof["factors"], list) and 1 <= len(proof["factors"]) <= n
            and all(type(v) is int and 0 <= v <= TRIPLES ** n for v in proof["factors"]),
            "invalid factorization")
    value = bounds.lower(proof)
    require(value <= TRIPLES ** n, "impossible factor product")
    return value


def check_shape(key, s):
    family = key.partition("/")[0]
    require(s.keys() == {"atoms", "optional", "paths", "identity", "components"}
            and uint(s["atoms"], 1) and s["atoms"] <= 32
            and uint(s["optional"]) and s["optional"] <= 32
            and uint(s["paths"]) and s["paths"] <= s["atoms"]
            and uint(s["components"], 1) and s["components"] <= s["atoms"]
            and type(s["identity"]) is bool
            and (not s["identity"] or s["paths"] == s["atoms"] == 1)
            and bool(s["paths"]) == (family in {"paths", "c2rpqs"})
            and bool(s["optional"]) == (family == "opts"), "inconsistent query profile")


def classify(key, row, domain, reference, motif):
    require(row.keys() == {"shape", "static", "bounded"}, "invalid proof fields")
    s = row["shape"]
    check_shape(key, s)
    atoms = s["atoms"] + s["optional"]
    static, bounded = (check_factors(row[name], atoms) for name in ("static", "bounded"))
    require(static <= bounded, "lost lower bound")
    exact = row["bounded"]["exact"]
    if s["optional"] or s["paths"]:
        require(not exact and not row["static"]["exact"], "overclaim on partial pattern")
    if row["static"]["exact"]:
        require(exact and static == bounded, "changed exact count")
    lower = max(bounded, domain if s["identity"] else 0, motif if key == MOTIF else 0)
    if reference:
        require(lower <= reference["rows"] and (not exact or lower == reference["rows"]),
                "known answer contradicts local certificate")
    if static > CAP:
        return "exact_product" if exact else "mandatory_or_edge"
    if bounded > CAP:
        return "star_witness"
    if key == MOTIF and motif > CAP:
        return "correlated_witness"
    if lower > CAP:
        return "identity_witness"
    if reference and reference["rows"] > CAP:
        return "independent_over"
    if exact:
        return "exact_empty" if lower == 0 else "exact_within_rows"
    if reference:
        return "independent_" + reference["kind"]
    return "unresolved"


OVER = {"exact_product", "mandatory_or_edge", "star_witness", "correlated_witness",
        "identity_witness", "independent_over"}


def analyze(folder, evidence):
    results, fresh = sweeps(folder)
    require(evidence.keys() == {"format", "sweeps", "private_transcript_sha256", "calls",
                                "source_manifest_sha256", "controls", "proofs", "motif"}
            and evidence["format"] == "crj-memory-prefix-v1" and evidence["sweeps"] == fresh
            and evidence["source_manifest_sha256"] == wd.SUPPORT["full_manifest_sha256"]
            and sha(evidence["private_transcript_sha256"]), "identity")
    calls = evidence["calls"]
    require(calls.keys() == {"iri", "count", "seek"} and all(uint(v, 1) for v in calls.values())
            and sum(calls.values()) <= 60_000, "probe budget")

    matches = Counter()
    known = controls(results)
    require(list(known) == list(evidence["controls"]), "missing measured control")
    for key, proof in evidence["controls"].items():
        value = check_factors(proof, 32)
        require(value <= known[key], "impossible lower bound on measured control")
        if proof["exact"]:
            require(value == known[key], "exact control mismatch")
            matches[results[IDS].states[key]] += 1

    domain, refs = references()
    keys = selected(results)
    require(list(evidence["proofs"]) == keys, "incomplete refusal ledger")
    trace = evidence["motif"]
    ablation = {str(n): bounds.replay(trace, n, TRIPLES) for n in (1, 2, 4, 8, 16, 32, 64, 128, 256)}
    motif = ablation["256"]["lower"]
    labels = {k: classify(k, evidence["proofs"][k], domain, refs.get(k), motif) for k in keys}
    over = [k for k in keys if labels[k] in OVER]
    profiles, clocks = {}, {}

    for family in sorted({k.partition("/")[0] for k in keys}):
        group = [k for k in keys if k.partition("/")[0] == family]
        shapes = [evidence["proofs"][k]["shape"] for k in group]
        profiles[family] = dict(slots=len(group), disconnected=sum(s["components"] > 1 for s in shapes),
                                over=sum(labels[k] in OVER for k in group),
                                classes=Counter(labels[k] for k in group))

    for tag, arm in results.items():
        def exposure(group):
            return dict(states=Counter(arm.states[k] for k in group),
                        wall=corpus.distribution(arm.clocks[k][0] for k in group))

        clocks[tag] = dict(all=exposure(keys), over=exposure(over), by_class={
            label: exposure([k for k in keys if labels[k] == label]) for label in sorted(set(labels.values()))})

    return dict(format="crj-memory-refusals-v1", evidence_sha256=digest(encoded(evidence)), refs=REFERENCE,
                denominator=len(keys), common_all=sum(all(arm.states[k] == "memory_limit" for arm in results.values())
                                                       for k in keys),
                over=len(over), controls=dict(available=len(known), exact=matches),
                references={k: refs[k] for k in keys if k in refs}, motif_ablation=ablation,
                classes=Counter(labels.values()), profiles=profiles, exposure=clocks, labels=labels)


def report(folder):
    raw = gzip.decompress((folder / "memory/proofs.json.gz").read_bytes())
    evidence = parse(raw)
    require(raw == encoded(evidence), "noncanonical evidence")
    return analyze(folder, evidence)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--verify", type=Path)
    args = parser.parse_args()
    body = encoded(report(args.folder))
    if args.verify:
        require(body == args.verify.read_bytes(), "regenerated memory report differs")
    else:
        sys.stdout.buffer.write(body)


if __name__ == "__main__":
    main()
