"""Verify post-hoc HDT commitments separately from the isolated V3 reference."""

import argparse
import inspect
from pathlib import Path

from . import gap_compare as primary, gap_isolated, gap_provenance, hdt_pairs as pairs, hdt_witness as witness
from audit_pack import encoded, fingerprint, parse, require, same, sha, uint
from docs.vldb.cardinality import java
from prepare import digest
import run

PUBLIC = witness.PLAN.with_name("supplement.json")
PIN = "3547590e7d94c93dd274103ca338862088d4b0080e127b1c058ea7cffef54332"
FORMAT = "wdbench-hdt-supplement-v1"
REFUSAL = "c2rpqs/469"
PANELS = {"pairs": pairs, "witness": witness}
SEALED = {
    "pairs": dict(**witness.scope.PAIR,
                  isolated="68ccc2478f035eb8d87f217ea92888e6fd52f8fbdc1d0a7ab81fc91c7770676d"),
    "witness": dict(registration=witness.REGISTRATION,
                    samples="120bdb060212a73c0a2ced45d8e8fa26b3b592f644a8c830ab2aa1d6735d198d",
                    runtime="e71d74e5badd4e95ac6ed4705c0b2cf376fcf473b21844205c413a058f81f4ce",
                    isolated="b79bf21b21a8f9ee133ac2560901ef164b53b8ae0c0689b9d41f2953ffe11db1"),
}


def identity():
    # Both readers use the same isolated-bag decoder. Its code is already
    # committed by the primary registration. Bind the panel-specific gates too.
    plan = gap_isolated.registration()
    modules = (pairs, pairs.scope, witness, witness.scope)
    code = {m.__name__.split(".")[-1]: digest(Path(m.__file__).read_bytes()) for m in modules}
    return dict(format=FORMAT, isolated_v3_sha256=primary.V3, manifest_sha256=plan["manifest_sha256"],
                blank_node_check=run.ISOLATED_BNODES, verifier_sha256=code)


def registration(name):
    module = PANELS[name]
    raw = module.PLAN.read_bytes()
    require(digest(raw) == module.REGISTRATION == SEALED[name]["registration"], "changed HDT registration")
    plan = parse(raw)
    graph, _ = java.dependencies()
    require(same(graph, plan["graph"]), "changed HDT graph")
    for path, expected in plan["source_sha256"].items():
        require(digest((java.BENCH / path).read_bytes()) == expected, "changed HDT implementation")
    if name == "witness":
        require(same(plan["verifier_sha256"], witness.verifier_hashes())
                and digest(inspect.getsource(witness.term).encode()) == plan["term_decoder_sha256"]
                and plan["primary_outcomes"] == gap_isolated.PROOF_SHA
                and plan["primary_registration"] == gap_isolated.primary.REGISTRATION
                and plan["manifest_sha256"] == primary.paired_cases.FULL
                and same(plan["pair_control"], witness.scope.PAIR), "different witness evidence")
    else:
        require(plan["primary_plan"] == gap_isolated.primary.REGISTRATION, "different pair evidence")
    return plan


def check_runtime(name, plan, record):
    # The public projection omits local paths, clock observations and all result terms.
    module = PANELS[name]
    _, jars = java.dependencies()
    runtime = dict(registration=module.REGISTRATION, engine=module.ENGINE, java=record["java"],
                   classes=record["classes"], jars=digest(encoded(jars)), syntax=digest(witness.syntax(plan)),
                   graph=plan["graph"])
    fields = {"sealed", "java", "classes", "cases"}
    if name == "witness":
        fields.add("index_receipt_sha256")
        require(sha(record["index_receipt_sha256"]), "missing witness index receipt")
        runtime.update(index_receipt_sha256=record["index_receipt_sha256"], samples_sha256=SEALED[name]["samples"])
    require(record.keys() == fields and same(record["sealed"], SEALED[name])
            and digest(encoded(runtime)) == SEALED[name]["runtime"], "changed sealed HDT runtime")


def project(name, directory, source, schedule):
    module = PANELS[name]
    report, doc = module.verify(source, directory)
    if name == "pairs":
        require(not doc["ordinary"]["answers"], "unregistered ordinary pair answer")
        doc = doc["isolated"]
    require(same(schedule, {k: doc[k] for k in schedule}), "different HDT query schedule")
    sealed = dict(report["provenance"], isolated=digest(encoded(doc)))
    require(same(sealed, SEALED[name]), "different sealed HDT transcript")
    raw, meta = ((directory / f).read_bytes() for f in ("samples.jsonl", "runtime.json"))
    require((digest(raw), digest(meta)) == (sealed["samples"], sealed["runtime"]), "changed during projection")
    runtime = parse(meta)
    cases = {}
    for row in map(parse, raw.splitlines()):
        value = [*row["typed"], row.get("blank_nodes", 0)] if row["status"] == "ok" else row["status"]
        cases[row["case"]] = value
    record = dict(sealed=sealed, java=runtime["java"], classes=runtime["classes"], cases=cases)
    if name == "witness":
        record["index_receipt_sha256"] = runtime["index_receipt_sha256"]
    return record


def capture(source, v3, pair_dir, witness_dir):
    raw = v3.read_bytes()
    require(digest(raw) == primary.V3, "wrong isolated V3 export")
    doc = parse(raw)
    schedule = {k: doc[k] for k in gap_provenance.SCHEDULE}
    require(digest(encoded(schedule)) == primary.paired_cases.FULL, "different full manifest")
    return dict(identity(), pairs=project("pairs", pair_dir, source, schedule),
                witness=project("witness", witness_dir, source, schedule))


def targets(name, plan, cases, controls):
    """Return only complete targets. No count-only or control credit."""
    require(list(cases) == plan["order"] == [*plan["controls"], *plan["targets"]], "changed HDT assignments")
    accepted = {}
    for key, value in cases.items():
        if name == "pairs" and key == REFUSAL:
            require(value == "oversized_rows", "pair refusal changed")
            continue
        require(isinstance(value, list) and len(value) == 3 and fingerprint(value[:2])
                and uint(value[2]) and value[2] <= value[0], "invalid HDT commitment")
        if key in plan["controls"]:
            require(same(value, controls[key]), "HDT control mismatch")
            continue
        require(value[2] > 0, "target without blank nodes")
        if name == "witness":
            require(value[0] == plan["targets"][key]["rows"], "witness length mismatch")
        accepted[key] = value
    if name == "witness":
        require(same(accepted[witness.scope.POSITIVE], accepted[witness.scope.REFLEXIVE]),
                "positive and reflexive bags differ")
    count, rows = (14, 328318) if name == "witness" else (2, 8484)
    require(len(accepted) == count and sum(v[0] for v in accepted.values()) == rows, "wrong HDT target coverage")
    return accepted


def verify(record):
    fixed = identity()
    require(record.keys() == fixed.keys() | PANELS.keys() and same({k: record[k] for k in fixed}, fixed),
            "different reference or verifier")
    bags, _, blanks = gap_provenance.reference_data(run.ISOLATED_BNODES, primary.V3)
    require(len(bags) == 1249, "different V3 cohort")
    known = {k: [*v, blanks.get(k, 0)] for k, v in bags.items()}
    groups, locks = {}, {}
    for name in PANELS:
        plan = registration(name)
        check_runtime(name, plan, record[name])
        for key, sha256 in plan["query_sha256"].items():
            require(locks.setdefault(key, sha256) == sha256, "incompatible HDT query locks")
        require(plan["targets"].keys().isdisjoint(known), "overlapping target")
        additions = targets(name, plan, record[name]["cases"], known)
        known.update(additions)  # pair target 507 is also a witness control
        groups[name] = additions
    require(digest(encoded(record)) == PIN, "uncommitted HDT projection")
    return groups


def load():
    raw = PUBLIC.read_bytes()
    require(digest(raw) == PIN, "changed public HDT supplement")
    return verify(parse(raw))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("source", type=Path)
    cli.add_argument("isolated_v3", type=Path)
    cli.add_argument("pairs", type=Path)
    cli.add_argument("witness", type=Path)
    args = cli.parse_args()
    regenerated = capture(args.source, args.isolated_v3, args.pairs, args.witness)
    require(encoded(regenerated) == PUBLIC.read_bytes(), "different private projection")
    print({name: len(group) for name, group in load().items()})
