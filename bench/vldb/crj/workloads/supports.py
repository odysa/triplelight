#!/usr/bin/env python3
"""Bounded sets of seeds against an open incident relation, with an independent bag oracle."""
import argparse
from collections import defaultdict
import json
from pathlib import Path

from generate import canonical, digest, save

NAMES = ("common", "apart", "stagger", "return", "star", "repeat", "inverse", "guard", "missing")


def fixture(name, n):
    if name not in NAMES or not 1 <= n <= 1024:
        raise ValueError("unknown shape or seed count")
    stem = f"urn:support:{name}:{n}:"
    seeds = [f"{stem}s{i:04}" for i in range(n)]
    path, member, guard = [stem + x for x in ("path", "member", "guard")]
    links, incident = set(), set()
    anchor = stem + "start"
    facts = {(anchor, "urn:select", s) for s in seeds}
    chosen = set(seeds)
    if name == "guard":
        chosen = set(seeds[1::3])
        facts.update((s, guard, anchor) for s in chosen)
    chain = [f"{stem}hub{i}" for i in range(24)]
    if name != "apart":
        links.update(zip(chain, chain[1:]))
    for i, s in enumerate(seeds):
        if name == "apart":
            arm = [f"{stem}solo{i}:{j}" for j in range(8)]
            links.update(zip(arm, arm[1:] + [s]))
            incident.add((stem + f"x{i}", arm[0]))
        elif name != "missing":
            links.add((chain[-1], s))
            if name == "stagger":
                bridge = [f"{stem}delay{i}:{j}" for j in range(i % 16)]
                links.discard((chain[-1], s))
                links.update(zip([chain[-1]] + bridge, bridge + [s]))
            if name == "return" and i % 3 == 0:
                links.add((s, chain[0]))
        if name in ("star", "return", "missing"):
            incident.add((stem + f"x{i}", s))
        # Real, unproductive incident edges force a nonselective join order
        # to expand a product even though they cannot affect any solution.
        for j in range(4):
            incident.add((f"{stem}dust{i}:{j}", f"{stem}off{i}:{j}"))
    for i, key in enumerate(chain):
        leaf = "same" if name == "repeat" else f"y{i}"
        incident.add((stem + leaf, key))
    facts.update((x, member, key) for x, key in incident)
    facts.update((t, path, s) if name == "inverse" else (s, path, t) for s, t in links)
    zero = name in ("star", "missing")
    closure = ("^" if name == "inverse" else "") + f"<{path}>" + ("*" if zero else "+")
    suffix = f" . ?s <{guard}>+ <{anchor}>" if name == "guard" else ""
    query = f"SELECT ?s ?x WHERE {{ <{anchor}> <urn:select> ?s . ?x (<{member}>/{closure}) ?s{suffix} }} ORDER BY ?s ?x".encode()

    # This evaluator walks forward from every distinct middle vertex.
    # It never computes a mask or reads an execution trace.
    outgoing = defaultdict(set)
    for x, y in links:
        outgoing[x].add(y)
    rows = []
    for leaf, key in incident:
        seen, work = ({key} if zero else set()), [key]
        while work:
            for v in outgoing[work.pop()]:
                if v not in seen:
                    seen.add(v)
                    work.append(v)
        rows.extend((s, leaf) for s in chosen & seen)
    bindings = [{k: dict(type="uri", value=v) for k, v in zip(("s", "x"), pair)} for pair in sorted(rows)]
    body = json.dumps({"head": {"vars": ["s", "x"]}, "results": {"bindings": bindings}}).encode()
    return facts, query, dict(id=f"{name}-{n}", family=name, n=n, variables=["s", "x"],
                              query_sha256=digest(query), typed=canonical(body, False),
                              ordered=canonical(body, True))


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
    manifest = dict(format="crj-workloads-v1", split="supports", sizes=list(sizes), triples=len(all_edges),
                    graph_sha256=digest(graph), cases=cases)
    save(folder / "manifest.json", manifest)
    return manifest


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("output", type=Path)
    p.add_argument("--sizes", type=int, nargs="+", default=[8, 64, 129])
    args = p.parse_args()
    print(generate(args.output, args.sizes)["graph_sha256"])
