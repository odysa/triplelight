#!/usr/bin/env python3
"""Directed associations between multi-label keys and an independent closure oracle."""
import argparse
from collections import defaultdict
import json
from pathlib import Path

from generate import canonical, digest, save

FAMILIES = ("skew", "guard", "both", "multi", "inverse", "star", "empty", "cycle", "boundary", "overflow")


def fixture(family, size):
    if family not in FAMILIES or not 8 <= size <= 8192:
        raise ValueError("invalid family or size")
    stem = f"urn:domain:{family}:{size}:"
    p, q, r, g, guard = [stem + x for x in ("label", "edge", "path", "guard", "yes")]
    width = dict(boundary=128, overflow=129).get(family, 13)
    multi = family in ("multi", "inverse", "empty")
    inverse, star = family == "inverse", family == "star"
    ids = [f"{stem}s{i:05}" for i in range(size)]
    palette = [f"{stem}v{i:03}" for i in range(width)]
    labels = defaultdict(set)
    for i, key in enumerate(ids):
        skew = family in ("skew", "guard", "both") and i % 9
        for offset in range(4 if multi else 1):
            labels[key].add(palette[0 if skew else ((i * 17) + 3 * offset) % width])
    # Each group really is a BGP edge. Self-associations and repeated
    # endpoints at different subjects contribute separate bindings.
    associations = {(key, ids[(i + j) % size]) for i, key in enumerate(ids)
                    for j in range(5 if multi else 3)}
    arc = {(palette[j], palette[j + 1]) for j in range(width - 1) if j % 4 == 0}
    if family == "empty":
        arc = {(stem + "other", stem + "outside")}
    elif family == "cycle":
        arc.update((y, x) for x, y in list(arc))
    guarded = {x for i, x in enumerate(ids) if i % 4 != 3}
    facts = {(x, p, v) for x in ids for v in labels[x]}
    facts.update((x, q, y) for x, y in associations)
    facts.update((x, r, y) for x, y in arc)
    facts.update((x, g, guard) for x in guarded)
    prefix = f"?a <{p}> ?x . ?b <{p}> ?y . ?a <{q}> ?b ."
    if family in ("guard", "both"):
        prefix += f" ?a <{g}> <{guard}> ."
    if family == "both":
        prefix += f" ?b <{g}> <{guard}> ."
    path = f"?y <{r}>+ ?x" if inverse else f"?x <{r}>{'*' if star else '+'} ?y"
    query = f"SELECT ?a ?x ?b ?y WHERE {{ {prefix} {path} }} ORDER BY ?a ?x ?b ?y".encode()
    # Compute the relation by scalar fixed point first and enumerate the
    # complete product per link. Never consult either worker's verdicts.
    reach = set(arc)
    if star:
        reach.update((v, v) for v in palette)
    while True:
        extension = {(a, c) for a, b in reach for u, c in arc if b == u}
        if extension <= reach:
            break
        reach.update(extension)
    demands, out, count = set(), [], 0
    for a, b in associations:
        if family in ("guard", "both") and a not in guarded:
            continue
        if family == "both" and b not in guarded:
            continue
        for x in labels[a]:
            for y in labels[b]:
                pair = (y, x) if inverse else (x, y)
                count += 1
                demands.add(pair)
                if pair in reach:
                    out.append((a, x, b, y))
    variables = ["a", "x", "b", "y"]
    bindings = [{k: dict(type="uri", value=v) for k, v in zip(variables, row)} for row in sorted(out)]
    body = json.dumps({"head": {"vars": variables}, "results": {"bindings": bindings}}).encode()
    return facts, query, dict(id=f"{family}-{size}", family=family, n=size, variables=variables,
                              width=len(set.union(*labels.values())), demands=count, pairs=len(demands),
                              query_sha256=digest(query), typed=canonical(body, False),
                              ordered=canonical(body, True))


def generate(folder, sizes, families=FAMILIES):
    if not sizes or not families or len(set(sizes)) != len(sizes) or len(set(families)) != len(families):
        raise ValueError("choose nonempty distinct families and sizes")
    folder.mkdir()
    (folder / "queries").mkdir()
    all_edges, cases = set(), []
    for size in sizes:
        for family in families:
            facts, query, result = fixture(family, size)
            all_edges.update(facts)
            cases.append(result)
            (folder / "queries" / (result["id"] + ".rq")).write_bytes(query)
    graph = "".join(f"<{a}> <{p}> <{b}> .\n" for a, p, b in sorted(all_edges)).encode()
    (folder / "graph.nt").write_bytes(graph)
    manifest = dict(format="crj-workloads-v1", split="domains", sizes=list(sizes), families=list(families),
                    triples=len(all_edges), graph_sha256=digest(graph), cases=cases)
    save(folder / "manifest.json", manifest)
    return manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--sizes", type=int, nargs="+", default=[16, 129])
    parser.add_argument("--families", nargs="+", choices=FAMILIES, default=FAMILIES)
    args = parser.parse_args()
    print(generate(args.output, args.sizes, args.families)["graph_sha256"])
