#!/usr/bin/env python3
"""Bound self-return batches. Pair order is part of the adversarial input."""
import argparse
from pathlib import Path

from families import Batch, EDGE, Graph, node
from generate import Reachable, digest, save


def cases(g, n):
    def batch(name, order, **options):
        return Batch(name, n, [(x, x) for x in order], control="same", **options)

    ring = g.fresh(n)
    g.edges.update(zip(ring, ring[1:] + ring[:1]))
    yield batch("ring", ring)
    yield batch("inverse", ring[::-1], inverse=True)
    yield batch("bag", ring * 2 + ring[:1] * 8)

    line = g.fresh(n)
    g.edges.update(zip(line, line[1:]))
    mid = n // 2
    yield batch("line", line[mid:mid+1] + line[:mid] + line[mid+1:])
    # A short side ends immediately. Little negative information transfers.
    yield batch("endpoint", line)
    off = g.fresh(1)
    yield batch("identity", [line[0], *off, line[-1], line[-1]], plus=False)
    yield batch("missing", line, known=False)

    # The first root exhausts one side. Marking both partial sweeps
    # negative would incorrectly discard the isolated interior cycle.
    tail = g.fresh(n)
    g.edges.update(zip(tail, tail[1:]))
    g.edges.add((tail[-1], tail[mid]))
    yield batch("lollipop", tail)
    # A backward interval covers vertices outside the actual cycle.
    # A gap can reject a vertex, coverage alone cannot accept it.
    branch = g.fresh(n)
    g.edges.update((branch[0], v) for v in branch[1:])
    g.edges.add((branch[-1], branch[0]))
    yield batch("branch", branch)
    # Disjoint self-loops give immediate individual proofs and no reuse.
    loops = g.fresh(n)
    g.edges.update((v, v) for v in loops)
    yield batch("loops", loops)


def generate(folder, sizes):
    if not sizes or any(n < 5 or n % 2 != 1 for n in sizes) or len(set(sizes)) != len(sizes):
        raise ValueError("distinct odd sizes of at least five required")
    g = Graph()
    tests = [c for n in sizes for c in cases(g, n)]
    oracle = Reachable(g.edges)
    folder.mkdir()
    (folder / "queries").mkdir()
    graph = folder / "graph.nt"
    graph.write_bytes("".join(f"<{node(s)}> <{EDGE}> <{node(t)}> .\n" for s, t in sorted(g.edges)).encode())
    meta = dict(format="crj-workloads-v1", split="returns", graph_sha256=digest(graph.read_bytes()),
                triples=len(g.edges), sizes=list(sizes), cases=[])
    for c in tests:
        name = f"{c.family}-{c.n}"
        query = c.query()
        (folder / "queries" / (name + ".rq")).write_bytes(query)
        meta["cases"].append(dict(id=name, family=c.family, n=c.n, variables=c.variables,
                                  query_sha256=digest(query), **oracle.check(c)))
    save(folder / "manifest.json", meta)
    return meta


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("output", type=Path)
    p.add_argument("--sizes", type=int, nargs="+", default=[31, 127, 511])
    args = p.parse_args()
    print(generate(args.output, args.sizes)["graph_sha256"])
