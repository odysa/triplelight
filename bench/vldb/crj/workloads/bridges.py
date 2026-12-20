#!/usr/bin/env python3
"""Closed-form bag oracles for two unary guards separated by a path."""
import argparse
import json
from pathlib import Path

from generate import canonical, digest, save

NAMES = ("shared", "disjoint", "staggered", "cycles", "identity", "repeated",
         "reject", "absent", "inverse", "reversed", "wide")


def fixture(family, n):
    if family not in NAMES or not 1 <= n <= 1024:
        raise ValueError("unregistered family or seed count")
    stem = f"urn:bridge:{family}:{n}:"
    g, h, p, q, r = [stem + i for i in ("seed", "guard", "path", "near", "far")]
    root, end = stem + "root", stem + "end"
    seeds = [stem + f"s{i:04}" for i in range(n)]
    facts = {(s, g, root) for s in seeds}
    valid = [stem + "yes", stem + "also"]
    facts.update((v, h, end) for v in valid)
    # The seed and terminal predicates both have paths with redundant witnesses.
    facts.add((valid[1], h, valid[0]))
    facts.update((s, g, seeds[i-1]) for i, s in enumerate(seeds) if i)
    rows = []
    shared = [stem + f"c{i}" for i in range(12)]
    common = family not in {"disjoint", "identity", "absent"}
    if common:
        facts.update((u, p, v) for u, v in zip(shared, shared[1:]))
        if family == "cycles":
            facts.add((shared[-1], p, shared[0]))
            facts.add((shared[0], p, shared[0]))
    for i, seed in enumerate(seeds):
        if common:
            path = [seed]
            if family == "staggered":
                path.extend(stem + f"d{i}:{j}" for j in range(i % 12))
            path.append(shared[0])
            facts.update((u, p, v) for u, v in zip(path, path[1:]))
        elif family == "disjoint":
            facts.add((seed, p, stem + f"k{i}"))
        # A broad, unselected BGP produces only rejected bindings. Keep
        # these witnesses in both guards' complement even for star.
        for j in range(32 if family == "wide" else 2):
            x = stem + f"dust{i}:{j}"
            facts.update([(x, q, stem + f"off{i}:{j}"), (x, r, stem + "no")])
    keys = shared if common else (seeds if family == "identity" else [stem + f"k{i}" for i in range(n)])
    for j, key in enumerate(keys):
        x = stem + ("same" if family == "repeated" else f"x{j}")
        facts.add((x, q, key))
        leaves = [stem + "no"] if family == "reject" else valid
        facts.update((x, r, y) for y in leaves)
        # No traversal in the reference. In the shared cases every seed
        # reaches every key, otherwise the match is diagonal or empty.
        if family not in {"reject", "absent"}:
            for s in seeds if common else [seeds[j]]:
                rows.extend([(s, x)] * len(valid))

    first = f"?s <{g}>+ <{root}>"
    last = f"?m <{h}>+ <{end}>"
    middle = f"?s <{p}>" + ("*" if family == "identity" else "+") + " ?k"
    if family == "inverse":
        first, middle, last = f"<{root}> ^(<{g}>+) ?s", f"?k ^(<{p}>+) ?s", f"<{end}> ^(<{h}>+) ?m"
    guards = [first, middle, last]
    if family == "reversed":
        guards.reverse()
    body = " . ".join([f"?x <{q}> ?k", f"?x <{r}> ?m", *guards])
    query = f"SELECT ?s ?x WHERE {{ {body} }} ORDER BY ?s ?x".encode()
    variables = ["s","x"]
    bindings = [{k: dict(type="uri", value=v) for k, v in zip(variables, pair)} for pair in sorted(rows)]
    wire = json.dumps({"head":{"vars":variables},"results":{"bindings":bindings}}).encode()
    return facts, query, dict(id=f"{family}-{n}",family=family,n=n,variables=variables,
                              query_sha256=digest(query),typed=canonical(wire,False),ordered=canonical(wire,True))


def generate(folder, sizes):
    if not sizes or len(set(sizes)) != len(sizes):
        raise ValueError("distinct sizes required")
    folder.mkdir()
    (folder / "queries").mkdir()
    all_edges, cases = set(), []
    for n in sizes:
        for name in NAMES:
            facts, query, result = fixture(name, n)
            all_edges.update(facts)
            cases.append(result)
            (folder / "queries" / (result["id"] + ".rq")).write_bytes(query)
    graph = "".join(f"<{a}> <{p}> <{b}> .\n" for a, p, b in sorted(all_edges)).encode()
    (folder / "graph.nt").write_bytes(graph)
    manifest = dict(format="crj-workloads-v1", split="bridges", sizes=list(sizes), triples=len(all_edges),
                    graph_sha256=digest(graph), cases=cases)
    save(folder / "manifest.json", manifest)
    return manifest


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("output", type=Path)
    p.add_argument("--sizes", type=int, nargs="+", default=[8, 64, 129])
    args = p.parse_args()
    print(generate(args.output, args.sizes)["graph_sha256"])
