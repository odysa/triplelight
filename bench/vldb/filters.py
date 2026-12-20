#!/usr/bin/env python3
"""Generate FILTER controls with repeated, mixed and unique terms.

    python3 bench/vldb/filters.py "$work"
    "$A/triplelight" build-disk "$work/data.nt" "$work/store" --build-external
    python3 bench/vldb/modes.py "$work/queries" "$work/store" "$work/ab.json" \
        --baseline "$A" --release "$B" --runs 9
    python3 bench/vldb/filters.py "$work" --check "$work/ab.json"

One result per query. Derive every expected integer by enumerating subjects
outside TripleLight and check all supplied query bytes as well as typed results.
"""
import argparse
import hashlib
import json
from pathlib import Path

from degree import integer
from run_queries import load_queries

TYPE = "http://www.w3.org/2001/XMLSchema#integer"
FILTERS = {
    "01-unary": ("?s <urn:reading> ?v", "?v > 503"),
    "02-two-sided": ("?s <urn:reading> ?v", "?v >= 101 && ?v <= 290"),
    "03-reference": ("?s <urn:reading> ?v . <urn:sensor> <urn:limit> ?k", "?v < ?k + 120 && ?v > ?k - 120"),
    "04-pairs": ("?s <urn:reading> ?v . ?s <urn:limit> ?k", "?v * 2 <= ?k + 42"),
    "05-unique": ("?s <urn:serial> ?v", "?v > 54321"),
    "06-unique-pairs": ("?s <urn:reading> ?v . ?s <urn:serial> ?k", "?k < ?v * 77"),
    "07-lexical": ("?s <urn:reading> ?v", 'CONTAINS(STR(?v), "3")'),
    "08-unique-text": ("?s <urn:reading> ?v", 'CONTAINS(STR(?s), "7")'),
    "09-error": ("?s <urn:reading> ?v", "1 / (?v - 500) > 0"),
}


def queries():
    return {k: f"SELECT (COUNT(*) AS ?n) WHERE {{ {body} . FILTER ({expr}) }}\n"
            for k, (body, expr) in FILTERS.items()}


def records(n):
    for i in range(n):
        yield i, i * 13 % 997, (181, 457, 973)[i % 3]


def generate(root, n):
    directory = root / "queries"
    directory.mkdir(parents=True)
    for k, q in queries().items():
        (directory / (k + ".rq")).write_text(q)
    with (root / "data.nt").open("x", encoding="ascii") as f:
        f.write(f'<urn:sensor> <urn:limit> "479"^^<{TYPE}> .\n')
        for i, v, k in records(n):
            for p, x in [("reading", v), ("limit", k), ("serial", i)]:
                f.write(f'<urn:r{i}> <urn:{p}> "{x}"^^<{TYPE}> .\n')


def check(root, n, report):
    counts = dict.fromkeys(FILTERS, 0)
    for i, v, k in records(n):
        tests = [v > 503, 101 <= v <= 290, 359 < v < 599, v * 2 <= k + 42,
                 i > 54321, i < v * 77, "3" in str(v), "7" in str(i), v > 500]
        for key, passed in zip(counts, tests, strict=True):
            counts[key] += passed
    supplied = dict(load_queries(str(root / "queries")))
    if supplied != queries() or report["queries"].keys() != counts.keys():
        raise ValueError("changed queries")
    for key, count in counts.items():
        if report["query_sha256"][key] != hashlib.sha256(supplied[key].encode()).hexdigest():
            raise ValueError(f"query digest differs for {key}")
        if list(integer(count)) != report["queries"][key]["answer"]:
            raise ValueError(f"unexpected typed result for {key}, expected {count}")
    print(json.dumps(counts))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    cli.add_argument("directory", type=Path)
    cli.add_argument("--subjects", type=int, default=200000)
    cli.add_argument("--check", type=Path)
    args = cli.parse_args()
    if args.subjects < 1:
        cli.error("need at least one subject")
    if args.check:
        check(args.directory, args.subjects, json.loads(args.check.read_text()))
    else:
        generate(args.directory, args.subjects)
