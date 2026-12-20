#!/usr/bin/env python3
"""Join a private compressed dispatch diagnostic to a checked WDBench Jena pack offline."""

import argparse
from pathlib import Path

import audit
import audit_pack as evidence
from audit_pack import encoded, parse, require
from packed_dispatch import ARMS, shape
from prepare import cases, digest, manifest
from run import ISOLATED_BNODES, TRIPLES, graph


def check_population(receipt, population):
    full = manifest(population, "full")
    require(digest(encoded(full)) == evidence.SUPPORT["full_manifest_sha256"], "unknown query corpus")
    cohort = receipt["cohort"]
    require(cohort in ("all", "pairs", "single", "multi"), "invalid cohort")
    selected = [c for c in population if cohort == "all" or shape(c) == cohort
                or (cohort == "pairs" and shape(c) in ("single", "multi"))]
    expected = {**manifest(selected, "full"), **graph(False), **evidence.LIMITS,
                "expected_triples": TRIPLES, "manifest_sha256": evidence.STORE,
                "blank_node_check": ISOLATED_BNODES, "selected": len(selected),
                "population": len(population), "stats": False, "cache_mib": 1024,
                "memory_mib": 1024, "rayon_num_threads": 2}
    require(all(evidence.same(receipt[k], v) for k, v in expected.items()), "receipt identity or budget")
    require(list(receipt["binaries"]) in (["http"], ["ids"], ["http", "ids"])
            and all(evidence.sha(v) for v in receipt["binaries"].values()), "worker digests")
    require(next(iter(receipt["flags"]), None) == "off" and all(
        key in ARMS and value == dict(seed=ARMS[key][0], tail=ARMS[key][1])
        for key, value in receipt["flags"].items()), "invalid ablations")
    return {c.key: shape(c) for c in selected}


def checked_outcomes(rows, shapes):
    require([row["case"] for row in rows] == list(shapes), "missing, duplicate or out-of-order cases")
    outcomes = {}
    for row in rows:
        key = row["case"]
        require(row["shape"] == shapes[key], "case shape")
        require(all(evidence.uint(n) for n in row["events"].values()), "invalid event count")
        if row["status"] == "ok":
            value = row["typed"]
            require(isinstance(value, list) and len(value) == 2 and evidence.uint(value[0])
                    and value[0] <= evidence.LIMITS["max_rows"] and evidence.sha(value[1])
                    and row.get("id_rows", value[0]) == value[0], "invalid typed result")
        else:
            require(row["status"] in evidence.FAILURES and "typed" not in row, "invalid failure")
            value = row["status"]
        outcomes[key] = value
    return outcomes


def compare(args):
    source = args.reference.read_bytes()
    pack = parse(source)
    evidence.validate(pack)
    require(pack["suite"] == "full" and list(pack["modes"]) == ["jena"], "need full Jena pack")
    jena = pack["modes"]["jena"]["outcomes"]
    meta = (args.dispatch / "receipt.json").read_bytes()
    receipt = parse(meta)
    shapes = check_population(receipt, cases(args.source, "full"))
    scope = args.scope.read_bytes()
    groups = audit.groups(list(shapes), audit.dimensions(parse(scope)))
    ledger = (args.dispatch / "samples.jsonl").read_bytes()
    require(ledger.endswith(b"\n"), "incomplete ledger")
    rows = [parse(line) for line in ledger.splitlines()]
    arms = [(mode, arm) for mode in receipt["binaries"] for arm in receipt["flags"]]
    require([(r["mode"], r["arm"]) for r in rows] == [a for a in arms for _ in shapes],
            "wrong arm or ledger length")
    result = dict(reference_sha256=digest(source), scope_sha256=digest(scope),
                  samples_sha256=digest(ledger), receipt_sha256=digest(meta),
                  reference_graph=pack["graph"], diagnostic_graph=receipt["graph_variant"],
                  cross_variant=pack["graph"] != receipt["graph_variant"], results={})
    for i, (mode, arm) in enumerate(arms):
        samples = rows[i * len(shapes):(i + 1) * len(shapes)]
        trial = checked_outcomes(samples, shapes)
        subsets = dict(all=groups["all"], covered=groups["mapping_insensitive"], unknown=groups["mapping_unknown"])
        for category in ("single", "multi"):
            subsets[category] = [k for k, s in shapes.items() if s == category]
        subsets["packed_seed"] = [r["case"] for r in samples if r["events"].get("seed.packed-seed")]
        subsets["single_project"] = [r["case"] for r in samples if r["shape"] == "single" and r["events"]]
        joined = {name: audit.join(jena, trial, keys) for name, keys in subsets.items()}
        # Preserve which side was incomplete, including the two-sided failures.
        joined["unpaired"] = {k: [audit.status(jena[k]), audit.status(trial[k])] for k in trial
                              if audit.status(jena[k]) != "ok" or audit.status(trial[k]) != "ok"}
        result["results"][f"{mode}.{arm}"] = joined
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("dispatch", type=Path)
    parser.add_argument("reference", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--scope", type=Path,
                        default=Path(__file__).resolve().parents[2] / "results/vldb-wave68/scope.json")
    args = parser.parse_args()
    result = compare(args)
    # Save every mismatch before returning an error.
    with args.output.open("xb") as out:
        out.write(encoded(result))
    if any(group["all"]["counts"]["mismatch"] for group in result["results"].values()):
        raise SystemExit("typed mismatches recorded")


if __name__ == "__main__":
    main()
