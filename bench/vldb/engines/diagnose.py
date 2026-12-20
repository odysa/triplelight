#!/usr/bin/env python3
"""Explain discrepancies using decoded JSON from separate, untimed BSBM probes.

An explanation requires a full answer matching the original digest before
any changes. This check produces no timing or speed ratios.
"""
import argparse
import gzip
import json
from pathlib import Path
import re

from compare import BENCH, SUITES, require, run_queries

XSD = "http://www.w3.org/2001/XMLSchema#"
DATASETS = ("bsbm-pc28500", "bsbm100m")


def digest(response, ordered):
    return run_queries.canonical(json.dumps(response), ordered)


def tied_order(query, left, right):
    """Recognize the BSBM single-key DESC form with no secondary order."""
    match = re.search(r"\bORDER\s+BY\s+DESC\(\?(\w+)\)\s+LIMIT\s+\d+\s*$", query, re.I)
    if not match or digest(left, False) != digest(right, False):
        return False
    key = match[1]
    # A bag match alone could still hide a wrong order. Require the same
    # fully bound RDF order key at every position, including duplicates.
    a, b = (response["results"]["bindings"] for response in (left, right))
    return all(x.get(key) is not None and x[key] == y.get(key) for x, y in zip(a, b, strict=True))


def explain(original, reference, observed, query, engine, baseline=None):
    ordered = "ORDER BY" in query.upper()
    require(digest(original, ordered) == observed, "diagnostic response differs from measured response")
    if baseline is not None:
        require(digest(baseline, ordered) == reference, "reference probe differs from timed answer")
    if reference == observed:
        return 0, False
    changes = 0
    for row in original["results"]["bindings"]:
        for term in row.values():
            if term.get("type") != "literal" or "xml:lang" in term:
                continue
            if engine == "virtuoso" and term.get("datatype") == XSD + "string":
                del term["datatype"]
            elif engine == "qlever" and term.get("datatype") == XSD + "int":
                term["datatype"] = XSD + "integer"
            else:
                continue
            changes += 1
    if changes and digest(original, ordered) == reference:
        return changes, False
    require(baseline is not None and tied_order(query, original, baseline),
            "datatype edits and tied keys cannot explain the difference")
    return changes, True


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("root", type=Path, help="raw results directory")
    cli.add_argument("--dataset", choices=DATASETS, default=DATASETS[0])
    args = cli.parse_args()
    root, dataset = args.root, args.dataset
    ref = json.loads((root / f"modes-{dataset}.json").read_text())["queries"]
    queries = dict(run_queries.load_queries(str(BENCH / SUITES[dataset])))
    require(ref.keys() == queries.keys(), "missing reference queries")
    baseline = {}
    if dataset == "bsbm100m":
        with gzip.open(root / f"probe-{dataset}.json.gz") as file:
            baseline = json.load(file)
        require(baseline.keys() == queries.keys(), "missing reference probes")
    for engine, paths in [("qlever", ["qlever/qlever", "qlever/qlever-default", "replay/qlever-replay"]),
                          ("virtuoso", ["virtuoso/virtuoso"])]:
        for path in paths:
            with gzip.open(root / f"{engine}/probe-{dataset}.json.gz") as file:
                probe = json.load(file)
            measured = json.loads((root / f"{path}-{dataset}.json").read_text())
            require(probe.keys() == measured.keys() == queries.keys(), "different query sets")
            cells, ties = {}, []
            for key, query in queries.items():
                edits, tied = explain(probe[key], ref[key]["answer"], measured[key]["rows_sha256"],
                                      query, engine, baseline.get(key))
                if tied:
                    ties.append(key)
                if edits:
                    cells[key] = edits
            print(path, "datatype edits", len(cells), "affected cells", sum(cells.values()), cells,
                  "tied order", ties)


if __name__ == "__main__":
    main()
