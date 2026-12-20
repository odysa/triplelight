#!/usr/bin/env python3
"""Generate fixed-endpoint path producers or check their memory limits."""
import argparse
import json
import os
from pathlib import Path
import re
import tempfile
import urllib.error
import urllib.request

if __package__:
    from .path_membership import NS, canonical, digest, iri, prepare_store, reaches
    from .run_queries import server
else:
    from path_membership import NS, canonical, digest, iri, prepare_store, reaches
    from run_queries import server


def graph(items, width):
    edges = {("middle", "via", "goal")}
    for i in range(items):
        a = f"i{i}"
        edges.add((a, "entry", "tag"))
        for j in range(width):
            x = f"x{i}_{j}"
            edges.update([(a, "edge", x), (x, "inverse", a), (x, "cohort", "yes"), (x, "all", "goal")])
            if i % 16 == 0 and j < 2:
                edges.update([(x, "loop", x), (x, "via", "middle")])
    return edges


def query(body):
    return f"PREFIX : <{NS}> SELECT * WHERE {{ {body} }}\n"


def cases(edges):
    """Materialize the selected relation before joining, preserving all witnesses."""
    owners = {s for s, p, o in edges if p == "entry" and o == "tag"}
    pairs = [(s, o) for s, p, o in edges if p == "edge"]
    reached = reaches(edges, "via", "goal", False)
    hits = [(s, o) for s, o in pairs if o in reached]
    all_hits = reaches(edges, "all", "goal", False)

    def case(name, body, columns, rows):
        bindings = [dict(zip(columns, map(iri, row), strict=True)) for row in rows]
        return name, query(body), {"head": {"vars": list(columns)}, "results": {"bindings": bindings}}

    leaf = reaches(edges, "via", "x0_0", True)
    yield case("edge_probe", "?i :edge ?x . ?x :via* :x0_0", "ix",
               ((i, x) for i, x in pairs if x in leaf))
    yield case("edge", "?i :edge ?x . ?x :via+ :goal", "ix", hits)
    yield case("edge_all", "?i :edge ?x . ?x :all+ :goal", "ix",
               ((i, x) for i, x in pairs if x in all_hits))
    entry = "?i :entry :tag . "
    connected = [(i, x) for i, x in hits if i in owners]
    yield case("pair", entry + "?i :edge ?x . ?x :via+ :goal", "ix", connected)
    yield case("pair_all", entry + "?i :edge ?x . ?x :all+ :goal", "ix",
               ((i, x) for i, x in pairs if i in owners and x in all_hits))
    yield case("inverse", entry + "?x :inverse ?i . :goal ^(:via*) ?x", "ix",
               ((i, x) for x, p, i in edges if p == "inverse" and i in owners and x in reached))
    yield case("hidden", entry + "?i :edge/:via+ :goal", "i", ((i,) for i, _ in connected))
    cohort = [(i, x) for i, x in connected if (x, "cohort", "yes") in edges]
    yield case("three", entry + "?i :edge ?x . ?x :cohort :yes . ?x :via+ :goal", "ix", cohort)
    yield case("after", entry + "?i :edge ?x . ?x :via+ :goal . ?x :cohort :yes", "ix", cohort)

    yield case("product", entry + "?j :edge ?x . ?x :via+ :goal", "ijx",
               ((i, j, x) for i in owners for j, x in hits))
    reverse = [(j, x) for x, p, j in edges if p == "inverse" and x in reached]
    yield case("product_inverse", entry + "?x :inverse ?j . ?x :via* :goal", "ijx",
               ((i, j, x) for i in owners for j, x in reverse))
    yield case("product_hidden", entry + "?j :edge/:via+ :goal", "ij",
               ((i, j) for i in owners for j, _ in hits))
    missing = reaches(edges, "via", "missing", True)
    yield case("product_miss", entry + "?j :edge ?x . ?x :via* :missing", "ijx",
               ((i, j, x) for i in owners for j, x in pairs if x in missing))
    yield case("constant", entry + "?x :cohort :yes . ?x :via+ :goal", "ix",
               ((i, x) for i in owners for x in reached if (x, "cohort", "yes") in edges))
    yield case("repeat", entry + "?x :loop ?x . ?x :via* :goal", "ix",
               ((i, x) for i in owners for x in reached if (x, "loop", x) in edges))
    yield case("prior", "?x :via :middle . " + entry + "?x :via+ :goal", "ix",
               ((i, x) for i in owners for x in reached if (x, "via", "middle") in edges))


def request(url, text, trace):
    start = os.fstat(trace.fileno()).st_size
    req = urllib.request.Request(url, data=text, headers={"Content-Type": "application/sparql-query",
                                                          "Accept": "application/sparql-results+json"})
    try:
        with urllib.request.urlopen(req, timeout=120) as reply:
            answer = canonical(reply.read(), False)
    except urllib.error.HTTPError as e:
        if e.code != 503 or b"needs more memory than its budget" not in e.read():
            raise
        answer = None
    plan = os.pread(trace.fileno(), 65536, start).decode(errors="replace")
    labels = re.findall(r"\b(?:strategy|access|path_selection|edge_ids|edge_bytes)=[a-zA-Z0-9-]+", plan)
    return dict(answer=answer, status=503 if answer is None else 200, plan=labels)


def check_coverage(results):
    expected = {
        "edge_probe": "strategy=path-probe",
        "edge": "strategy=path-scan",
        "edge_all": "access=path-membership",
        "product": "access=path-membership",
        "pair": "access=path-membership",
        "repeat": "path_selection=late",
    }
    missing = {name: label for name, label in expected.items() if label not in results[name]["plan"]}
    if missing:
        raise RuntimeError(f"missing plans: {missing}")


def pressure(args, *, guard, recovery, guard_bytes, coverage):
    root = args.directory
    oracle = json.loads((root / "oracle.json").read_text())
    if args.memory_mib <= 0 or guard_bytes(oracle) <= args.memory_mib * 2**20:
        raise ValueError("use a positive budget smaller than the unfiltered result")
    if digest(root / "store" / "MANIFEST") != oracle["manifest_sha256"]:
        raise ValueError("store changed")
    queries = {}
    for k, checksum in oracle["query_sha256"].items():
        path = root / "queries" / f"{k}.rq"
        if digest(path) != checksum:
            raise ValueError(f"query changed: {k}")
        queries[k] = path.read_bytes()

    report = dict(stats=args.stats, memory_mib=args.memory_mib, oracle_sha256=digest(root / "oracle.json"), versions={})
    for label, binary in [("A", args.baseline), ("B", args.binary)]:
        if binary is None:
            continue
        with tempfile.TemporaryFile() as trace, server(
            binary, root / "store", args.stats, plan_log=trace, query_memory_mib=args.memory_mib
        ) as (url, _):
            results = {}
            for k, text in queries.items():
                result = request(url, text, trace)
                if result["answer"] != oracle["answers"][k] and not (label == "A" and result["status"] == 503):
                    raise RuntimeError(f"{label}/{k} failed under budget")
                results[k] = result
            results["unfiltered"] = request(url, guard.encode(), trace)
            results["recovery"] = request(url, queries[recovery], trace)
            if results["unfiltered"]["status"] != 503 or results["recovery"]["answer"] != oracle["answers"][recovery]:
                raise RuntimeError(f"{label} failed the broad query or recovery check")
            report["versions"][label] = dict(binary_sha256=digest(binary), results=results)
            print(label, sum(results[k]["status"] == 200 for k in queries), "of", len(queries), "answered")
    args.output.write_text(json.dumps(report, indent=2) + "\n")
    if args.require_coverage:
        coverage(report["versions"]["B"]["results"])


def pressure_options(sub):
    check = sub.add_parser("pressure")
    check.add_argument("directory", type=Path)
    check.add_argument("output", type=Path)
    check.add_argument("--binary", type=Path, required=True)
    check.add_argument("--baseline", type=Path)
    check.add_argument("--memory-mib", type=int, default=1)
    check.add_argument("--no-stats", dest="stats", action="store_false", help="use greedy HTTP plans")
    check.add_argument("--require-coverage", action="store_true", help="verify the default physical plans")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    make = sub.add_parser("prepare")
    make.add_argument("directory", type=Path)
    make.add_argument("--binary", type=Path, required=True)
    make.add_argument("--items", type=int, default=96)
    make.add_argument("--width", type=int, default=8)
    pressure_options(sub)
    args = parser.parse_args()
    if args.command == "prepare":
        if args.items < 1 or args.width < 2:
            parser.error("need positive items and width >= 2")
        edges = graph(args.items, args.width)
        prepare_store(args.directory, args.binary, edges, cases(edges), items=args.items, width=args.width)
    else:
        # The unfiltered product has three visible TermId columns.
        pressure(args, guard=query("?i :entry :tag . ?j :edge ?x . ?x :all+ :goal"), recovery="pair",
                 guard_bytes=lambda o: o["items"] ** 2 * o["width"] * 24, coverage=check_coverage)


if __name__ == "__main__":
    main()
