#!/usr/bin/env python3
"""Explain oversized disconnected BGP products separately from original answer completion."""

import argparse
from collections import Counter
import json
import math
from pathlib import Path
import re

from audit_pack import LIMITS, STORE, SUPPORT, encoded, parse, require
from packed_compare import checked_outcomes, unpack, validate
from packed_dispatch import instrument, shape, triples
from prepare import cases, digest, manifest
from run import TRIPLES, check_body
from worker import session


def components(atoms):
    """All positions matter, including variables in predicate position."""
    groups = []
    for i, atom in enumerate(atoms):
        columns = {t for t in atom if t.startswith(b"?")}
        merged = [i]
        others = []
        for known, positions in groups:
            if known.isdisjoint(columns):
                others.append((known, positions))
            else:
                columns.update(known)
                merged.extend(positions)
        groups = others + [(columns, merged)]
    return [[atoms[i] for i in sorted(ids)] for _, ids in groups]


def count_query(atoms):
    body = b" . ".join(b" ".join(atom) for atom in atoms)
    return b"SELECT (COUNT(*) AS ?n) WHERE { " + body + b" }"


def classify(counts, cap):
    # A verified empty component makes the entire product empty even
    # when another diagnostic could not complete.
    if 0 in counts:
        return "zero", 0
    if None in counts:
        return "unknown", None
    product = math.prod(counts)
    return ("over_cap" if product > cap else "under_cap"), product


def count(worker, query):
    record, body = worker.ask(query)
    if body is not None:
        record.update(check_body(body, {"n"}, 1, record.get("id_rows")))
    if record["status"] != "ok":
        return {"status": record["status"]}
    try:
        rows = parse(body)["results"]["bindings"]
        cell = rows[0]["n"]
        if (len(rows) == 1 and cell["type"] == "literal"
                and cell.get("datatype") == "http://www.w3.org/2001/XMLSchema#integer"
                and re.fullmatch(r"[0-9]+", cell["value"])):
            return {"status": "ok", "count": int(cell["value"])}
    except (ValueError, KeyError, IndexError, TypeError):
        pass
    return {"status": "invalid_answer"}


def screen(source, public, include_connected):
    validate(public)
    population = cases(source, "full")
    require(digest(encoded(manifest(population, "full"))) == SUPPORT["full_manifest_sha256"],
            "unknown corpus")
    records = unpack(public["attempts"]["ids.off"], public["shapes"], False)
    checked_outcomes(records, public["shapes"])
    baseline = {r["case"]: r for r in records}
    summary, inputs = {}, {}
    for case in population:
        if case.key not in baseline or case.category != "multiple_bgps":
            continue
        status = baseline[case.key]
        require(status["shape"] == shape(case), "shape differs")
        groups = components(triples(case))
        if not include_connected and len(groups) == 1:
            continue
        hashes = []
        for group in groups:
            query = count_query(group)
            key = digest(query)
            hashes.append(key)
            inputs[key] = query
        summary[case.key] = dict(original=status["status"], original_rows=status.get("id_rows"),
                                 components=hashes)
    return summary, inputs


def run(args):
    data = args.dispatch.read_bytes()
    summary, queries = screen(args.source, parse(data), args.include_connected)
    print("Cases by original status and component count",
          Counter((v["original"], len(v["components"])) for v in summary.values()),
          "unique COUNTs", len(queries), flush=True)
    if args.screen_only:
        return
    require(digest((args.store / "MANIFEST").read_bytes()) == STORE, "wrong mapped store")
    args.memory_mb = args.cache_mb = 1024
    args.expected_triples, args.startup_timeout = TRIPLES, 180
    args.max_bytes, args.max_rows = LIMITS["max_bytes"], LIMITS["max_rows"]
    args.timeout, args.grace = LIMITS["timeout_s"], LIMITS["grace_s"]
    results = {}
    mode, binary = ("http", args.http) if args.http else ("ids", args.ids)
    report = dict(protocol="disconnected-count-diagnostic-v1", dispatch_sha256=digest(data),
                  base_sha256=STORE, binary_sha256=digest(binary.read_bytes()), mode=mode,
                  limits=LIMITS, cache_mib=1024, memory_mib=1024, rayon_num_threads=2,
                  stats=False, cases=summary, diagnostics=results)
    args.output.touch(exist_ok=False)
    with instrument(binary, "off", "off") as (wrapper, _), session(mode, wrapper, args) as worker:
        for key, query in queries.items():
            results[key] = count(worker, query)
            args.output.write_bytes(encoded(report))
    mismatches = []
    for key, entry in summary.items():
        counts = [results[k].get("count") for k in entry["components"]]
        category, rows = classify(counts, args.max_rows)
        entry.update(outcome=category, product=rows)
        if entry["original_rows"] is not None and rows is not None and entry["original_rows"] != rows:
            mismatches.append(key)
    report["mismatches"] = mismatches
    args.output.write_bytes(encoded(report))
    print("Diagnostic only", Counter((v["original"], v["outcome"]) for v in summary.values()), flush=True)
    if mismatches:
        raise SystemExit("component count differs from the complete embedded count")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("dispatch", type=Path, help="portable receipt including ids.off")
    parser.add_argument("store", type=Path)
    parser.add_argument("output", type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--http", type=Path)
    mode.add_argument("--ids", type=Path)
    parser.add_argument("--include-connected", action="store_true")
    parser.add_argument("--screen-only", action="store_true", help="no worker execution")
    run(parser.parse_args())


if __name__ == "__main__":
    main()
