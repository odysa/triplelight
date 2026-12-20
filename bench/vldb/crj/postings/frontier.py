"""Replay generated tails and tradeoff inputs against each price and both optima."""
import argparse
import json
from pathlib import Path
import re

from ...wdbench.prepare import digest
from ..oracle.graph import Graph
from ..prefixes.flow import Checked
from ..workloads.families import Batch
from .check import compare
from .mixed import ALPHAS, curve, square
from .model import Prices
from .report import check
from .synthetic import verify_occurrences

# Full manifests from the generator at 2bf004273573266fb3e3551b017d743bc7596833.
MANIFESTS = {
    "tails": "90e5b810f02269f80e96e2478966b16f45514ac106bfd362a87f2bbdf805af62",
    "tradeoff": "8819e93bfc05acbdb666ae18d9ac6783d0ac64096ba547b6816102915e2720ea",
}


def batches(folder):
    """Strictly round-trip the checked template, never parse arbitrary SPARQL."""
    raw = (folder / "manifest.json").read_bytes()
    if digest(raw) not in MANIFESTS.values():
        raise ValueError("expected a complete registered split")
    manifest = json.loads(raw)
    graph = (folder / "graph.nt").read_bytes()
    if digest(graph) != manifest["graph_sha256"]:
        raise ValueError("graph commitment changed")
    arcs = [(int(s), int(t)) for s, t in re.findall(
        rb"<urn:crj:n(\d+)> <urn:crj:edge> <urn:crj:n(\d+)> \.", graph)]
    if len(arcs) != manifest["triples"]:
        raise ValueError("unknown graph template")
    relation = Graph({v for edge in arcs for v in edge}, arcs)
    for meta in manifest["cases"]:
        query = (folder / "queries" / (meta["id"] + ".rq")).read_bytes()
        rows = [(int(s), int(t)) for s, t in re.findall(rb"<urn:crj:n(\d+)> <urn:crj:n(\d+)>", query)]
        batch = Batch(meta["family"], meta["n"], rows, inverse=meta["inverse"],
                      control="order" if meta["family"] == "shared-hits" else "")
        if digest(query) != meta["query_sha256"] or query != batch.query():
            raise ValueError("unexpected query template or order")
        yield relation, batch, meta


def trial(graph, case, meta, meeting, solver=None):
    pairs = list(dict.fromkeys(case.pairs))

    def evaluate(prices):
        row, answers = compare(graph, pairs, case.plus, case.inverse, meeting, prices=prices, solver=solver)
        verify_occurrences(case, answers, meta)
        if not row["bound"]["exact"]:
            raise ValueError("incomplete inspection")
        if case.family.startswith("tradeoff-"):
            endpoints = (square(case.n, m) for m in (0, case.n))
            expected = min(prices.alpha*u + prices.beta*d for u, d in endpoints)
            if row["bound"]["lower"] != expected:
                raise ValueError("cut disagrees with square formula")
        if prices.alpha:
            check(dict(row, rows=len(case.pairs)))
        return row

    unit = evaluate(Prices())
    unit["prefix_opt"] = evaluate(Prices(alpha=0, beta=1))["bound"]["lower"]
    weighted = [evaluate(Prices(alpha=a, beta=1)) for a in ALPHAS]
    curve(unit, weighted)
    return dict(id=meta["id"], model=unit["model"], typed=meta["typed"], ordered=meta["ordered"],
                pairs=len(pairs), posting_opt=unit["bound"]["lower"], delivery_opt=unit["prefix_opt"],
                memo=unit["memo"], union=unit["union"],
                weighted={str(r["alpha"]): dict(opt=r["bound"]["lower"], **r["union"]) for r in weighted})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--flow", type=Path)
    args = parser.parse_args()
    solver = Checked(args.flow.resolve(strict=True)) if args.flow else None
    for graph, case, meta in batches(args.folder):
        for meeting in (False, True):
            print(json.dumps(trial(graph, case, meta, meeting, solver), sort_keys=True), flush=True)


if __name__ == "__main__":
    main()
