"""Reconstruct the frozen ten query batches. Emit only public digests and aggregates."""
import json
import re

from ...wdbench.prepare import digest
from ..prefixes.capture import BUILDS, LARGE, MANIFEST, POLICIES, REFERENCE, cohort, reference
from ..prefixes.disk import open_relation
from ..prefixes.measure import demand_identity
from .check import replay


def _evidence(group):
    path = REFERENCE.parents[1] / "crj-prefixes" / (group + ".jsonl")
    meta, *rows = map(json.loads, path.read_bytes().splitlines())
    if meta["build"] != BUILDS[group] or meta["manifest"] != MANIFEST:
        raise ValueError("prefix evidence changed")
    return {(r["id"], r["strategy"]): r for r in rows}


def _inputs(reader, cases, store, directory, group, policy, solver, prices, evaluate):
    evidence = _evidence(group)
    ref = reference()
    with (directory / f"{policy}.trace").open("rb") as stream:
        for case in cases:
            old = evidence[case.key, policy]
            if old["trace_omitted"]:
                if case.key != LARGE or group != "original":
                    raise ValueError("unexpected missing trace")
                continue
            if old["typed"] != ref["answers"][case.key] or old["status"] != "ok":
                raise ValueError("independent typed answer mismatch")
            raw = stream.readline(128 * 1024**2)
            if not raw.endswith(b"\n") or digest(raw) != old["trace_sha256"]:
                raise ValueError("private trace does not match frozen prefix evidence")
            obj = json.loads(raw)
            del raw
            if obj["strategy"] != policy or demand_identity(obj) != old["demand_sha256"]:
                raise ValueError("incorrect private batch")
            ((iri, op),) = set(re.findall(rb"<([^<>]+/(?:P279|P361))>\)([+*])", case.query))
            if obj["plus"] != (op == b"+") or obj["inverse"]:
                raise ValueError("unexpected path shape")
            with open_relation(reader, store, ref["expected_triples"], iri.decode()) as graph:
                row = evaluate(graph, obj, solver=solver, prices=prices)
                row["reader_requests"] = graph.pages
            del obj, graph
            if row["pairs"] != old["pairs"] or any(row["memo"][k] != old[k] for k in ("events", "rounds", "edges")):
                raise ValueError("prefix counters disagree")
            yield dict(id=case.key, trace_sha256=old["trace_sha256"], demand_sha256=old["demand_sha256"],
                       rows=old["rows"], sources=old["sources"], targets=old["targets"],
                       prefix_opt=old["bound"]["lower"], **row)
        if stream.read(1):
            raise ValueError("unexpected additional private trace")


def wdbench(args, solver, evaluate=replay):
    for group in ("original", "expanded"):
        if args.group != "both" and args.group != group:
            continue
        cases = cohort(args.source, args.store, group)
        for policy in POLICIES:
            if args.policy in (policy, "both"):
                yield from _inputs(args.reader, cases, args.store, getattr(args, group), group,
                                   policy, solver, args.prices, evaluate)
