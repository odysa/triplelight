#!/usr/bin/env python3
"""Adversarial implicit products, generated in linear space and time per family."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from run_queries import canonical

FAMILIES = ("common", "decoy", "split", "diagonal", "negative", "skew", "inverse")
P = "urn:crj:edge"


def shape(family, n):
    m = max(1, n // 8) if family == "skew" else n
    count = n * m
    if family == "negative":
        count = 0
    if family == "diagonal":
        count = n
    if family == "split":
        count = (n // 2)**2 + (n - n // 2)**2
    return m, count


def fixture(family, n):
    m, answer = shape(family, n)
    name = f"{family}-{n}"
    marker = f"urn:crj:product:{name}"
    edges = set()

    def arc(u, v):
        edges.add((v, P, u) if family == "inverse" else (u, P, v))

    for i in range(n):
        s, t = f"{marker}:s{i}", f"{marker}:t{i}"
        edges.add((s, "urn:crj:left", marker))
        if i < m:
            edges.add((t, "urn:crj:right", marker))
        if family == "diagonal":
            arc(s, t)
            continue
        if family == "negative":
            arc(s, f"{marker}:source-sink")
            arc(f"{marker}:target-source", t)
            continue
        if family == "decoy":
            # These have lower lexical rank than the hub. Actual numeric
            # ranks are established separately by exporting the built graph.
            arc(s, f"{marker}:a{i}")
            arc(f"{marker}:b{i}", t)
        h = f"{marker}:h{i%2 if family == 'split' else 0}"
        arc(s, h)
        if i < m:
            arc(h, t)
    oriented = f"^<{P}>+" if family == "inverse" else f"<{P}>+"
    request = (f"SELECT (COUNT(*) AS ?count) WHERE {{ ?s <urn:crj:left> <{marker}> . "
               f"?t <urn:crj:right> <{marker}> . ?s {oriented} ?t }}").encode()
    term = dict(type="literal", value=str(answer), datatype="http://www.w3.org/2001/XMLSchema#integer")
    doc = json.dumps(dict(head=dict(vars=["count"]), results=dict(bindings=[dict(count=term)])))
    result = canonical(doc, False)
    meta = dict(id=name, family=family, n=n, sources=n, targets=m, rows=n*m, expected_count=answer,
                variables=["count"], query_sha256=hashlib.sha256(request).hexdigest(), typed=result, ordered=result)
    return edges, request, meta


def generate(folder, sizes, families=FAMILIES):
    if any(n < 1 for n in sizes) or len(set(sizes)) != len(sizes) or len(set(families)) != len(families):
        raise ValueError("positive unique sizes and distinct families required")
    folder.mkdir()
    queries = folder / "queries"
    queries.mkdir()
    cases, triples = [], 0
    graph = folder / "graph.nt"
    digest = hashlib.sha256()
    with graph.open("xb") as f:
        for n in sizes:
            for family in families:
                edges, query, meta = fixture(family, n)
                cases.append(meta)
                (queries / (meta["id"] + ".rq")).write_bytes(query)
                for s, p, t in sorted(edges):
                    line = f"<{s}> <{p}> <{t}> .\n".encode()
                    digest.update(line)
                    f.write(line)
                triples += len(edges)
    manifest = dict(format="crj-workloads-v1", split="products", graph_sha256=digest.hexdigest(),
                    triples=triples, cases=cases, sizes=sizes)
    (folder / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--sizes", type=int, nargs="+", default=[16, 128, 512])
    parser.add_argument("--families", choices=FAMILIES, nargs="+", default=list(FAMILIES))
    args = parser.parse_args()
    out = generate(args.output, args.sizes, args.families)
    print(len(out["cases"]), out["triples"], out["graph_sha256"])
