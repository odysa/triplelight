"""Turn private inputs into aggregate receipts. Never emit graph IDs or query text."""

import json
import re

from ...wdbench.prepare import digest
from .capture import BUILDS, MANIFEST, POLICIES, cohort, reference
from .disk import open_relation
from .flow import Checked
from .refine import Budget, assess

WIDE = Budget(pairs=524_288, events=1_048_576, extra_events=20_000_000, intersections=500_000_000)


def demand_identity(trace):
    fields = {k: trace[k] for k in ("plus", "inverse", "predicate_known", "pairs")}
    return digest(json.dumps(fields, separators=(",", ":")).encode())


def receipt(case, sample, trace_file, arm, args, budget):
    ref = reference()
    if sample["id"] != case.key:
        raise ValueError("query order changed")
    row = dict(id=case.key, strategy=arm, status=sample["status"])
    if sample["status"] == "ok":
        if sample["typed"] != ref["answers"][case.key]:
            raise ValueError("typed bag disagrees with HDT")
        row["typed"] = sample["typed"]
    batches = [b for b in sample["batches"] if b["eligible"]]
    if not batches and sample["status"] != "ok":
        return row
    (batch,) = batches
    if batch["strategy"] != arm or batch["fallback"]:
        raise ValueError("unexpected scheduler")
    row.update(
        {
            k: batch[k]
            for k in (
                "rows",
                "sources",
                "targets",
                "pairs",
                "events",
                "edges",
                "rounds",
                "peak_bytes",
                "trace_omitted",
            )
        }
    )
    if batch["trace_omitted"]:
        return row
    raw = trace_file.readline(128 * 1024**2)
    if not raw.endswith(b"\n"):
        raise ValueError("missing, oversized or truncated trace")
    row["trace_sha256"] = digest(raw)
    trace = json.loads(raw)
    del raw
    row["demand_sha256"] = demand_identity(trace)
    if any(trace[k] != batch[k] for k in ("plus", "inverse", "strategy", "predicate_known")):
        raise ValueError("dispatch and trace disagree")
    # The pinned query hashes fix both link and orientation. A second P361
    # site in 125 has a constant endpoint and is absent from the trace.
    ((iri, operator),) = set(re.findall(rb"<([^<>]+/(?:P279|P361))>\)([+*])", case.query))
    if batch["plus"] != (operator == b"+") or batch["inverse"]:
        raise ValueError("unexpected path form")
    with open_relation(args.binary, args.store, ref["expected_triples"], iri.decode()) as graph:
        solver = Checked(args.flow.resolve(strict=True)) if args.flow else None
        bound = assess(graph, trace, budget, solver=solver)
        row["reader_requests"] = graph.pages
    if (
        row["events"] != bound["work"]
        or row["rounds"] * 2 != bound["work"]
        or row["pairs"] != bound["pairs"]
        or row["sources"] != len({s for s, _ in trace["pairs"]})
        or row["targets"] != len({t for _, t in trace["pairs"]})
        or row["edges"] != sum(e[6] is not None for e in trace["events"])
    ):
        raise ValueError("trace counters disagree with dispatch")
    row["bound"] = bound
    return row


def solve(args):
    selected = cohort(args.source, args.store, args.build)
    budget = WIDE if args.build == "expanded" else Budget()
    meta = dict(
        build=BUILDS[args.build],
        manifest=MANIFEST,
        budget=vars(budget),
        worker_sha256=(args.private / "worker.sha256").read_text().strip(),
        reader_sha256=digest(args.binary.read_bytes()),
    )
    if args.flow:
        meta["flow_sha256"] = digest(args.flow.read_bytes())
    print(json.dumps(meta, sort_keys=True), flush=True)
    for arm in POLICIES:
        with (
            (args.private / f"{arm}.attempts").open() as samples,
            (args.private / f"{arm}.trace").open("rb") as traces,
        ):
            for case, line in zip(selected, samples, strict=True):
                result = receipt(case, json.loads(line), traces, arm, args, budget)
                print(json.dumps(result, sort_keys=True), flush=True)
            if traces.read(1):
                raise ValueError("unclaimed trace")
