"""Extend only the isolated V2 reference with the sealed, original-query Jena primary."""

import argparse
from collections import Counter
import inspect
from pathlib import Path

from . import blank_reference as primary, gap_bindings
from audit_pack import LIMITS, encoded, fingerprint, parse, require, same, sha, uint
from docs.vldb.cardinality import java
from factor_scope import pinned
from prepare import digest, manifest
import run

PROOF = primary.PLAN.with_name("primary.json")
PRIMARY_SHA = "c870d7535dc618117a1439088ae52b055c449d4dd8be2a47fdac8e4be8dd58b9"
PROOF_SHA = "cabad7778161610ba18885bb12dba182bc5dfe5bdb5ae069ef55a42fa0fde77f"
EXPORT_SHA = "c234608778c83fe0476dc99a43a6a4b986178caef9758aec30cabe50b5ad1504"
BASE = gap_bindings.EXPORTS[run.ISOLATED_BNODES]
FORMAT = "wdbench-blank-primary-v1"
INCOMPLETE = {"timeout", "client_timeout", "memory_limit", "oversized_bytes", "unsupported_bnode"}


def registration():
    raw = primary.PLAN.read_bytes()
    require(digest(raw) == primary.REGISTRATION, "different blank registration")
    plan = parse(raw)
    require(
        plan["blank_node_check"] == run.ISOLATED_BNODES
        and same(plan["limits"], LIMITS)
        and same(plan["graph"], java.dependencies()[0]),
        "wrong primary graph or limits",
    )
    for function in (run.unique_object, run.rename_isolated, run.check_body, run.canonical):
        name = function.__module__ + "." + function.__name__
        require(
            digest(inspect.getsource(function).encode()) == plan["inputs_sha256"][name],
            "different isolated comparator",
        )
    return plan


def runtime(plan, record):
    """Reconstruct the runtime receipt from its small release-specific fields and the pinned JARs."""
    require(record["classes"].keys() == primary.CLASS_FILES, "wrong Java driver set")
    artifacts = dict(sorted((record["classes"] | java.dependencies()[1]).items()))
    meta = dict(
        graph=plan["graph"],
        registration_sha256=primary.REGISTRATION,
        engine=primary.ENGINE,
        java=record["java"],
        heap_mib=record["heap_mib"],
        artifacts_sha256=artifacts,
    )
    primary.check_runtime(meta, plan)
    require(digest(encoded(meta)) == record["runtime_sha256"], "inconsistent runtime hash")


def projected(plan, cases, open_bag):
    """Gate controls before targets, and preserve every failed assignment without a partial digest."""
    require(list(cases) == plan["order"], "missing, extra or reordered primary assignments")
    bags, blanks, statuses = {}, {}, {}
    for key, value in cases.items():
        if key in plan["controls"]:
            require(same(value, [*plan["controls"][key], 0]), "failed primary control")
        elif isinstance(value, str):
            require(value in INCOMPLETE, "contradictory primary or unsupported status")
            statuses[key] = value
        else:
            target = plan["targets"][key]
            require(
                isinstance(value, list)
                and len(value) == 3
                and fingerprint(value[:2])
                and value[0] == target["rows"]
                and uint(value[2], 1)
                and value[2] <= value[0],
                "invalid blank answer",
            )
            if key == primary.scope.OPEN:
                require(
                    same(open_bag, target["bag"]) and value[2] == target["bag"]["blank_nodes"],
                    "different independent open-path bag",
                )
            bags[key], blanks[key], statuses[key] = value[:2], value[2], "ok"
    require(primary.scope.OPEN in bags or open_bag is None, "partial open-path result")
    require(bags and statuses.keys() == plan["targets"].keys(), "no usable primary result")
    coverage = {"all": Counter(statuses.values())}
    for key, state in statuses.items():
        coverage.setdefault(plan["targets"][key]["witness"], Counter())[state] += 1
    return bags, blanks, coverage


def verify(record):
    plan = registration()
    require(
        record.keys()
        == {
            "format",
            "registration_sha256",
            "reference_sha256",
            "samples_sha256",
            "runtime_sha256",
            "heap_mib",
            "java",
            "classes",
            "cases",
            "open_bag",
            "coverage",
        },
        "unexpected primary evidence",
    )
    require(
        record["format"] == FORMAT
        and record["registration_sha256"] == primary.REGISTRATION
        and record["reference_sha256"] == PRIMARY_SHA
        and sha(record["samples_sha256"]),
        "expected the sealed original-query primary",
    )
    runtime(plan, record)
    bags, blanks, coverage = projected(plan, record["cases"], record["open_bag"])
    require(same(coverage, record["coverage"]), "changed primary coverage")
    require(digest(encoded(record)) == PROOF_SHA, "changed primary evidence")
    return bags, blanks


def capture(source, folder):
    """Verify original assigned queries and both sealed ledgers. Keep no RDF terms, labels or timings."""
    path = folder / "reference.json"
    require(path.is_file() and digest(path.read_bytes()) == PRIMARY_SHA, "wrong or unsealed primary")
    doc = primary.verify(source, folder)
    require(
        doc["format"] == "wdbench-blank-reference-v1" and digest(encoded(doc)) == PRIMARY_SHA,
        "primary reference changed",
    )
    meta = (folder / "runtime.json").read_bytes()
    samples = (folder / "samples.jsonl").read_bytes()
    require(
        digest(meta) == doc["provenance"]["runtime"] and digest(samples) == doc["provenance"]["samples"],
        "primary changed during verification",
    )
    info = parse(meta)
    cases, open_bag = {}, None
    for line in samples.splitlines():
        row = parse(line)
        key = row["case"]
        require(key not in cases, "duplicate primary assignment")
        if row["status"] == "ok":
            cases[key] = [*row["typed"], row.get("blank_nodes", 0)]
            if key == primary.scope.OPEN:
                open_bag = row["open_bag"]
        else:
            cases[key] = row["status"]
    record = dict(
        format=FORMAT,
        registration_sha256=primary.REGISTRATION,
        reference_sha256=PRIMARY_SHA,
        samples_sha256=digest(samples),
        runtime_sha256=digest(meta),
        heap_mib=info["heap_mib"],
        java=info["java"],
        classes={k: info["artifacts_sha256"][k] for k in sorted(primary.CLASS_FILES)},
        cases=cases,
        open_bag=open_bag,
        coverage=doc["coverage"],
    )
    bags, _ = verify(record)
    require(
        same(bags, doc["answers"]) and same(doc["source_by_case"], dict.fromkeys(bags, "jena_hdt_isolated_v1")),
        "different primary answer set",
    )
    return record


def additions():
    raw = PROOF.read_bytes()
    require(digest(raw) == PROOF_SHA, "changed isolated primary evidence")
    return verify(parse(raw))


def combine(base, record):
    require(
        digest(encoded(base)) == BASE and base.get("blank_node_check") == run.ISOLATED_BNODES,
        "expected the frozen isolated V2 base",
    )
    bags, _ = verify(record)
    require(base["answers"].keys().isdisjoint(bags), "overlapping typed proofs")
    return dict(
        base,
        format="wdbench-combined-v3",
        provenance=dict(
            base["provenance"],
            isolated_v2=BASE,
            blank_registration=primary.REGISTRATION,
            blank_primary=PRIMARY_SHA,
            blank_evidence=PROOF_SHA,
        ),
        answers=base["answers"] | bags,
        source_by_case=base["source_by_case"] | dict.fromkeys(bags, "jena_hdt_isolated_v1"),
    )


def export(source, folder, base, output):
    raw_base = base.read_bytes()
    require(digest(raw_base) == BASE, "different isolated V2 bytes")
    doc = combine(parse(raw_base), capture(source, folder))
    raw = encoded(doc)
    require(digest(raw) == EXPORT_SHA, "changed V3 reference")
    receipt = dict(
        manifest(pinned(source), "full"),
        **run.graph(False),
        expected_triples=run.TRIPLES,
        blank_node_check=run.ISOLATED_BNODES,
    )
    with output.open("xb") as stream:
        stream.write(raw)
    checked = run.reference(output, receipt)
    require(not receipt["cross_variant"] and same(checked, doc["answers"]), "runner rejected V3")
    return len(checked), receipt["reference_sha256"]


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for name in ("source", "primary", "isolated_v2", "output"):
        cli.add_argument(name, type=Path)
    args = cli.parse_args()
    print(*export(args.source, args.primary, args.isolated_v2, args.output))
