#!/usr/bin/env python3
"""Explain discrepancies using decoded JSON from separate, untimed BSBM probes.

An explanation requires a full answer matching the original digest before
any changes. This check produces no timing or speed ratios.
"""
import argparse
import gzip
import json
from pathlib import Path

from compare import BENCH, require, run_queries

XSD = "http://www.w3.org/2001/XMLSchema#"
DATASET = "bsbm-pc28500"


def explain(original, reference, observed, ordered, engine):
    def signature():
        return run_queries.canonical(json.dumps(original), ordered)

    require(signature() == observed, "diagnostic response differs from measured response")
    if reference == observed:
        return 0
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
    require(changes and signature() == reference, "datatype edit alone cannot explain the difference")
    return changes


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("root", type=Path, help="vldb-wave22 raw results directory")
    root = cli.parse_args().root
    ref = json.loads((root / f"modes-{DATASET}.json").read_text())["queries"]
    queries = dict(run_queries.load_queries(str(BENCH / "bsbm")))
    require(ref.keys() == queries.keys(), "missing reference queries")
    for engine, paths in [("qlever", ["qlever/qlever", "qlever/qlever-default", "replay/qlever-replay"]),
                          ("virtuoso", ["virtuoso/virtuoso"])]:
        for path in paths:
            with gzip.open(root / f"{engine}/probe-{DATASET}.json.gz") as file:
                probe = json.load(file)
            measured = json.loads((root / f"{path}-{DATASET}.json").read_text())
            require(probe.keys() == measured.keys() == queries.keys(), "different query sets")
            cells = {}
            for key, query in queries.items():
                edits = explain(probe[key], ref[key]["answer"], measured[key]["rows_sha256"],
                                "ORDER BY" in query.upper(), engine)
                if edits:
                    cells[key] = edits
            print(path, "different queries", len(cells), "affected cells", sum(cells.values()), cells)


if __name__ == "__main__":
    main()
