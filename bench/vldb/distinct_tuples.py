#!/usr/bin/env python3
"""Generate exact DISTINCT controls and verify a modes.py comparison."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import subprocess
import sys

if __package__:
    from .run_queries import canonical
else:
    from run_queries import canonical

NS = "urn:tuple:"
INTEGER = "http://www.w3.org/2001/XMLSchema#integer"


def iri(value):
    return {"type": "uri", "value": NS + value}


def integer(value):
    return {"type": "literal", "datatype": INTEGER, "value": str(value)}


def graph(out, items):
    """Unique items, overlapping category domains and a small complete projection."""
    digest = hashlib.sha256()
    triples = 0
    groups, combinations = Counter(), set()
    for i in range(items):
        g, h, v = i % 64, (i // 64) % 8, i % 17
        groups[g, h] += 1
        combinations.add((g, h, v))
        edges = [("g", f"<{NS}g{g}>"), ("h", f"<{NS}h{h}>"), ("v", f'"{v}"^^<{INTEGER}>')]
        if i < 4096:
            edges.append(("sample", f"<{NS}g{g}>"))
        for p, o in edges:
            row = f"<{NS}i{i}> <{NS}{p}> {o} .\n".encode()
            out.write(row)
            digest.update(row)
            triples += 1
    return digest.hexdigest(), triples, groups, combinations


def queries(directory, items, triples, groups, combinations, full=False, group_controls=False):
    directory.mkdir()
    answers = {}

    def case(name, select, columns, bindings):
        (directory / f"{name}.rq").write_text(f"PREFIX : <{NS}> SELECT {select}\n")
        rows = {"head": {"vars": columns.split()}, "results": {"bindings": list(bindings)}}
        answers[name] = canonical(json.dumps(rows), False)

    counts = "(COUNT(DISTINCT *) AS ?d) (COUNT(*) AS ?n)"
    star = "?s :g ?g ; :h ?h ; :v ?v"
    duplicate = "{ ?s :g ?g } UNION { ?s :g ?g }"

    def count(name, body, distinct, total):
        case(name, f"{counts} WHERE {{ {body} }}", "d n",
             [{"d": integer(distinct), "n": integer(total)}])

    count("index", "?s ?p ?o", triples, triples)
    count("filter", "?s ?p ?o FILTER(BOUND(?o))", triples, triples)
    count("overlap", duplicate, items, 2 * items)
    count("projected", "{ SELECT ?g ?h ?v WHERE { " + star + " } }", len(combinations), items)
    count("one-key", "{ SELECT ?g WHERE { ?s :g ?g } }", min(items, 64), items)
    case("scalar", "(COUNT(DISTINCT ?g) AS ?n) WHERE { ?s :g ?g }", "n", [{"n": integer(min(items, 64))}])
    case("groups", "?g ?h " + counts + " WHERE { ?s :g ?g ; :h ?h } GROUP BY ?g ?h", "g h d n",
         (dict(g=iri(f"g{g}"), h=iri(f"h{h}"), d=integer(n), n=integer(n)) for (g, h), n in groups.items()))

    # Every item is its own group. Slicing the repeated counts keeps the
    # high-cardinality workload independent of tuple order and transport.
    for name, body, degree in [
        ("singleton", "?s :g ?g FILTER(BOUND(?s))", 1),
        ("repeated", duplicate, 2),
    ]:
        case(name, f"{counts} WHERE {{ {body} }} GROUP BY ?g ?s OFFSET {items - 17} LIMIT 17",
             "d n", [dict(d=integer(1), n=integer(degree))] * 17)

    if group_controls:
        sizes = Counter((i % 64, i % 17) for i in range(items))
        degrees = Counter((g, v) for g, _, v in combinations)
        case("groups-sparse", f"?v ?g {counts} (SUM(?v) AS ?sum) WHERE {{ {star} }} GROUP BY ?v ?g",
             "v g d n sum", (dict(v=integer(v), g=iri(f"g{g}"), d=integer(n), n=integer(n), sum=integer(v * n))
                              for (g, v), n in sizes.items()))
        case("groups-values", f"?v ?g {counts} (COUNT(DISTINCT ?h) AS ?k) (COUNT(DISTINCT STR(?h)) AS ?e) "
             f"WHERE {{ {star} }} GROUP BY ?v ?g", "v g d n k e",
             (dict(v=integer(v), g=iri(f"g{g}"), d=integer(n), n=integer(n),
                   k=integer(degrees[g, v]), e=integer(degrees[g, v])) for (g, v), n in sizes.items()))
        case("singleton-sparse", f"{counts} WHERE {{ {star} }} GROUP BY ?v ?s OFFSET {items - 17} LIMIT 17",
             "d n", [dict(d=integer(1), n=integer(1))] * 17)

    def distinct_size(name, select, body, expected):
        subquery = f"SELECT DISTINCT {select} WHERE {{ {body} }}"
        case(name, f"(COUNT(*) AS ?n) WHERE {{ {{ {subquery} }} }}", "n", [{"n": integer(expected)}])

    distinct_size("overlap-size", "?s ?g", duplicate, items)
    distinct_size("low-size", "?g ?h", "{ ?s :g ?g } UNION { ?s :h ?h }",
                  len({g for g, _ in groups}) + len({h for _, h in groups}))
    distinct_size("values-size", "?s ?g ?v", "VALUES ?v { 1 2 } ?s :g ?g", 2 * items)

    def projected():
        return (dict(g=iri(f"g{g}"), h=iri(f"h{h}"), v=integer(v)) for g, h, v in combinations)

    case("flat", f"DISTINCT ?v ?g ?h WHERE {{ {star} }}", "v g h", projected())
    case("materialized", f"DISTINCT ?v ?g ?h WHERE {{ {{ {star} }} UNION {{ {star} }} }}", "v g h", projected())
    case("sparse", f"DISTINCT ?v ?missing ?g WHERE {{ {star} }}", "v missing g",
         (dict(g=iri(f"g{g}"), v=integer(v)) for g, v in {(g, v) for g, _, v in combinations}))
    case("complete", "DISTINCT ?g ?s ?missing WHERE { ?s :sample ?g }", "g s missing",
         (dict(g=iri(f"g{i % 64}"), s=iri(f"i{i}")) for i in range(min(4096, items))))
    if full:
        case("complete-all", "DISTINCT ?g ?s ?missing WHERE { ?s :g ?g }", "g s missing",
             (dict(g=iri(f"g{i % 64}"), s=iri(f"i{i}")) for i in range(items)))
        case("partial-all", f"DISTINCT ?v ?s ?g WHERE {{ {star} }}", "v s g",
             (dict(g=iri(f"g{i % 64}"), s=iri(f"i{i}"), v=integer(i % 17)) for i in range(items)))
    return answers


def check(expected, report):
    measured = report["queries"]
    if measured.keys() != expected.keys():
        raise ValueError(f"query set differs: {sorted(measured.keys() ^ expected.keys())}")
    for name, answer in expected.items():
        if measured[name]["answer"] != answer:
            raise ValueError(f"incorrect typed answer for {name}: {measured[name]['answer']} != {answer}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work", type=Path, help="new directory for graph, queries, oracle, store and results")
    parser.add_argument("--items", type=int, default=120000)
    parser.add_argument("--full-projections", action="store_true", help="also emit item-sized result bags")
    parser.add_argument("--group-controls", action="store_true", help="include sparse and mixed value groups")
    parser.add_argument("--generate-only", action="store_true", help="write graph, queries and oracle only")
    parser.add_argument("--release", type=Path, default=Path("target/release"))
    parser.add_argument("--baseline", type=Path, help="second release directory for an ABBA comparison")
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument("--modes", nargs="+", choices=["http", "owned", "ids"], default=["http", "owned", "ids"])
    args = parser.parse_args()
    if args.items < 17 or args.runs < 1 or len(set(args.modes)) != len(args.modes):
        parser.error("need at least 17 items, a positive run count and distinct modes")
    work = args.work
    work.mkdir(parents=True)
    rdf, suite, store = work / "data.nt", work / "queries", work / "store"
    with rdf.open("wb") as out:
        sha, triples, groups, combinations = graph(out, args.items)
    answers = queries(suite, args.items, triples, groups, combinations, args.full_projections, args.group_controls)
    oracle = dict(items=args.items, triples=triples, data_sha256=sha, answers=answers)
    (work / "oracle.json").write_text(json.dumps(oracle, indent=2) + "\n")
    if args.generate_only:
        return
    builder = args.baseline or args.release
    subprocess.run([builder / "triplelight", "build-disk", rdf, store, "--parallel-load=1", "--orders=4",
                    "--build-external"], check=True)
    report = work / "modes.json"
    cmd = [sys.executable, Path(__file__).with_name("modes.py"), suite, store, report,
           "--release", args.release, "--runs", str(args.runs), "--modes", *args.modes]
    if args.baseline:
        cmd.extend(["--baseline", args.baseline])
    subprocess.run(cmd, check=True)
    check(answers, json.loads(report.read_text()))
    print(f"Verified all {len(answers)} typed answer bags against the generated oracle.")


if __name__ == "__main__":
    main()
