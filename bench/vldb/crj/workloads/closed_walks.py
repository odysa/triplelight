#!/usr/bin/env python3
"""Returning property paths with hidden variables and explicit multiplicities."""
from collections import Counter, defaultdict
from pathlib import Path
import argparse
import json

from generate import canonical, digest, save

FAMILIES = ("chain", "cycle", "funnel", "bridges", "cross", "spokes")


def edges(family, n):
    if family == "chain":
        return {(i, i+1) for i in range(n-1)}
    if family == "cycle":
        return {(i, (i+1) % n) for i in range(n)}
    if family == "funnel":
        return {(i, n) for i in range(n)} | {(n, n+1+i) for i in range(n)}
    if family == "bridges":
        return {(i, j) for i in range(n) for j in range(i, n)}
    if family == "cross":
        return {(i, i^1) for i in range(n)} | {(i, j) for i in range(n//2) for j in range(n//2, n)}
    if family == "spokes":
        return {(i, n) for i in range(n)} | {(n, i) for i in range(n)}
    raise ValueError("unknown family")


def answers(links):
    # For each start independently, compute the set of vertices that
    # can return to it. Enumerate both fixed links including all witnesses.
    outgoing, incoming = defaultdict(set), defaultdict(set)
    for i, j in links:
        outgoing[i].add(j)
        incoming[j].add(i)
    bag = Counter()
    for i in list(outgoing):
        from_here, work = set(), [i]
        while work:
            for j in incoming[work.pop()]:
                if j not in from_here:
                    from_here.add(j)
                    work.append(j)
        for j in outgoing[i]:
            bag[i] += len(outgoing[j] & from_here)
    return +bag


def generate(folder, sizes):
    if not sizes or len(set(sizes)) != len(sizes) or any(n%4 or not 4 <= n <= 256 for n in sizes):
        raise ValueError("use distinct multiples of four between 4 and 256")
    folder.mkdir()
    (folder / "queries").mkdir()
    triples, cases = [], []
    for n in sizes:
        for family in FAMILIES:
            name = f"{family}-{n}"
            stem = "urn:closed:" + name
            p = f"<{stem}:p>"
            links = edges(family, n)
            triples.extend(f"<{stem}:{i}> {p} <{stem}:{j}> .\n" for i, j in sorted(links))
            q = f"SELECT ?x WHERE {{ ?x ({p}/{p}/{p}+) ?x }} ORDER BY ?x".encode()
            (folder / "queries" / (name+".rq")).write_bytes(q)
            keys = sorted(f"{stem}:{i}" for i in answers(links).elements())
            data = [dict(x=dict(type="uri", value=v)) for v in keys]
            body = json.dumps(dict(head=dict(vars=["x"]),results=dict(bindings=data))).encode()
            cases.append(dict(id=name, family=family, n=n, query_sha256=digest(q), variables=["x"],
                              typed=canonical(body, False), ordered=canonical(body, True)))
    graph = "".join(triples).encode()
    (folder / "graph.nt").write_bytes(graph)
    result = dict(format="crj-workloads-v1", split="closed", graph_sha256=digest(graph),
                  triples=len(triples), sizes=list(sizes), cases=cases)
    save(folder / "manifest.json", result)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--sizes", type=int, nargs="+", default=[8, 32, 64])
    args = parser.parse_args()
    print(generate(args.output, args.sizes)["graph_sha256"])
