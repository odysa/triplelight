#!/usr/bin/env python3
"""Synthetic union-membership and single-anchor path controls."""
import argparse
from collections import defaultdict
import json
from pathlib import Path
import random

if __package__:
    from . import path_producers as producers
    from .path_membership import iri, prepare_store, reaches
else:
    import path_producers as producers
    from path_membership import iri, prepare_store, reaches


def case(name, body, columns, rows):
    bindings = [dict(zip(columns, map(iri, row), strict=True)) for row in rows]
    answer = {"head": {"vars": list(columns)}, "results": {"bindings": bindings}}
    return name, producers.query(body), answer


def union_graph(items, width):
    edges = producers.graph(items, width)
    for _, p, x in sorted(edges):
        if p == "edge":
            edges.add((x, "p", "a0" if (x, "via", "middle") in edges else "d0"))
    # Interleave two predicates on a successful path and a dead cycle.
    for prefix, last in [("a", "target"), ("d", "d0")]:
        for i in range(60):
            nxt = f"{prefix}{i+1}" if i < 59 else last
            edges.add((f"{prefix}{i}", "q" if i % 2 == 0 else "p", nxt))
    edges.update(("d0", "p", f"sink{i}") for i in range(64))
    edges.update((y, p + "r", x) for x, p, y in sorted(edges) if p in ("p", "q"))
    edges.update((f"src{i}", "q", "target") for i in range(25))
    return edges


def union_cases(edges):
    owners = sorted(k for k, p, o in edges if p == "entry" and o == "tag")
    merged = [(x, "link", y) for x, p, y in edges if p in ("p", "q")]
    hit = reaches(merged, "link", "target", False)
    further = reaches(merged, "link", "a31", True)
    accepted = sorted((k, x) for k, p, x in edges if p == "edge" and x in hit)
    pairs = [(k, x) for k, x in accepted if k in owners]
    head = "?i :entry :tag . ?i :edge ?x . "
    yield case("connected", head + "?x (:p|:q)+ :target", "ix", pairs)
    yield case("duplicate", head + "?x (:q|:p|:q|:absent)* :target", "ix", pairs)
    yield case("sequential", head + "?x (:p|:q)+ :target . ?x (:p|:q)* :a31", "ix",
               [(i, x) for i, x in pairs if x in further])
    yield case("reverse", head + ":target (^:p|^:q)+ ?x", "ix", pairs)
    yield case("mixed", head + "?x (:p|^:qr)+ :target", "ix", pairs)
    yield case("miss", head + "?x (:p|:q)+ :unknown", "ix", [])
    yield case("sparse", "?i :edge ?x . ?x (:p|:q)+ :target", "ix", accepted)
    yield case("product", "?i :entry :tag . ?j :edge ?x . ?x (:p|:q)+ :target", "ijx",
               ((i, j, x) for i in owners for j, x in accepted))
    yield case("hidden", "?i :entry :tag . ?j :edge/(:p|:q)+ :target", "ij",
               ((i, j) for i in owners for j, _ in accepted))
    yield case("single", head + "?x :via+ :goal", "ix", pairs)
    yield case("outer", head + "?x (:via+|:via+) :goal", "ix", pairs * 2)


def frontier_graph(items, width):
    edges = set()
    for i in range(items):
        edges.add((f"r{i:03}", "ring", f"r{(i+1)%items:03}"))
        edges.add((f"f{i:03}", "chain", f"f{i+1:03}"))
    for i in range(2048):
        edges.add(("hub", "edge", f"t{i:04}"))
        edges.add((f"t{i:04}", "entry", "hub"))
        if i % 2 == 0:
            edges.add(("hub", "other", f"t{i:04}"))
    for i in range(width):
        for j in range(width):
            edges.add((f"d{i:02}", "dense", f"d{j:02}"))
    rng = random.Random(85759)
    for i in range(384):
        for _ in range(4):
            j = rng.randrange(384)
            edges.add((f"m{i:03}", "p" if rng.randrange(2) else "q", f"m{j:03}"))
    # The first interval has a late escape and a cycle back to the anchor.
    edges.update([("t2035", "edge", "escape"), ("escape", "edge", "hub"),
                  (f"d{width-1:02}", "dense", "z"), ("z", "dense", "z")])
    return edges


def search(edges, source, arms, repeat):
    """Independent stack search on the union of oriented edge sets."""
    adjacency = defaultdict(set)
    for x, p, y in edges:
        if p in arms:
            adjacency[x].add(y)
        if "^" + p in arms:
            adjacency[y].add(x)
    result = set() if repeat == "+" else {source}
    stack = [source]
    while stack:
        for y in adjacency[stack.pop()]:
            if y not in result:
                result.add(y)
                if repeat != "?":
                    stack.append(y)
    return result


def frontier_cases(edges):
    for name, source, arms, repeat, inverse in [
        ("sinks", "hub", ["edge"], "+", False),
        ("backward", "hub", ["^entry"], "*", True),
        ("sinks2", "hub", ["other", "edge", "other"], "+", False),
        ("forward", "hub", ["^entry"], "+", False),
        ("dense", "d00", ["dense"], "+", False),
        ("dense_rev", "d00", ["^dense"], "*", True),
        ("optional", "hub", ["other", "edge"], "?", False),
        ("chain", "f000", ["chain"], "+", False),
        ("ring", "r000", ["ring"], "*", False),
        ("mixed", "m021", ["p", "^q"], "+", False),
        ("mixed_rev", "m222", ["p", "^q"], "*", True),
        ("divert", "m100", ["q", "p", "q"], "+", False),
        ("outside", "outside", ["edge"], "*", False),
        ("noreach", "outside", ["edge"], "+", False),
        ("control", "hub", ["edge"], "+", False),
    ]:
        parts = [("^:" if p.startswith("^") != inverse else ":") + p.lstrip("^") for p in arms]
        path = "(" + "|".join(parts) + ")" + repeat
        body = f"?x {path} :{source}" if inverse else f":{source} {path} ?x"
        hits = sorted(search(edges, source, arms, repeat))
        if name == "control":
            body = f":{source} ({path}|{path}) ?x"
            hits *= 2
        yield case(name, body, "x", ((x,) for x in hits))


def coverage(results):
    union = "connected" in results
    label = "access=path-membership" if union else "strategy=path-frontier"
    for name, result in results.items():
        if name not in ("unfiltered", "control", "outer") and label not in result["plan"]:
            raise RuntimeError(f"expected {label} on {name}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    make = sub.add_parser("prepare")
    make.add_argument("directory", type=Path)
    make.add_argument("--binary", type=Path, required=True)
    make.add_argument("--kind", choices=("union", "frontier"), required=True)
    make.add_argument("--items", type=int)
    make.add_argument("--width", type=int)
    producers.pressure_options(sub)
    args = parser.parse_args()
    if args.command == "prepare":
        union = args.kind == "union"
        items = args.items if args.items is not None else (96 if union else 320)
        width = args.width if args.width is not None else (8 if union else 40)
        if items < 1 or width < 2:
            parser.error("need positive items and width >= 2")
        edges = (union_graph if union else frontier_graph)(items, width)
        cases = (union_cases if union else frontier_cases)(edges)
        prepare_store(args.directory, args.binary, edges, cases, kind=args.kind, items=items, width=width)
    elif json.loads((args.directory / "oracle.json").read_text())["kind"] == "union":
        producers.pressure(args, guard=producers.query("?i :entry :tag . ?j :edge ?x . ?x (:all|:p)+ :goal"),
                           recovery="single", guard_bytes=lambda o: o["items"] ** 2 * o["width"] * 24,
                           coverage=coverage)
    else:
        producers.pressure(args, guard=producers.query("?x :ring+ ?y"), recovery="sinks",
                           guard_bytes=lambda o: o["items"] ** 2 * 16, coverage=coverage)


if __name__ == "__main__":
    main()
