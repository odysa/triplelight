#!/usr/bin/env python3
"""Synthetic stars with one or two anchored tests and overlapping leaves."""
import argparse
from collections import defaultdict
from pathlib import Path

if __package__:
    from .path_frontiers import case
    from .path_membership import prepare_store
    from .path_producers import pressure, pressure_options, query
else:
    from path_frontiers import case
    from path_membership import prepare_store
    from path_producers import pressure, pressure_options, query


def graph(items):
    edges = set()
    for i in range(items):
        s, x, y = f"s{i}", f"x{i}", f"y{i}"
        edges.update([(s, "edge", x), (s, "leaf", y), (s, "peer", y), (s, "tag", "active"),
                      ("catalog", "member", s), (x, "all", "goal"), ("s0", "wide", y)])
        if i < 512:
            edges.update([(s, "sample", x), (s, "seen", "tag"), (s, "hub", "x0")])
    edges.update([("s0", "edge", "x1"), ("s0", "edge", "x2"), ("s0", "peer", "y1"),
                  ("s0", "leaf", "y1"), ("s0", "leaf", "y2"), ("s2", "leaf", "y0"),
                  ("x1", "via", "x0"), ("x1", "via", "x2"), ("x2", "via", "x1"),
                  ("y1", "reach", "answer"), ("y2", "reach", "y1"),
                  ("s0", "support", "anchor"), ("s2", "support", "s0")])
    return edges


def cases(edges):
    tails = defaultdict(list)
    for a, p, b in sorted(edges):
        tails[a, p].append(b)

    def reaches(node, label, target, zero=False):
        if zero and node == target:
            return True
        stack = [node]
        seen = {node}
        while stack:
            for other in tails.get((stack.pop(), label), ()):
                if other == target:
                    return True
                if other not in seen:
                    stack.append(other)
                    seen.add(other)
        return False

    def passing(label="edge", path="via", goal="x0", zero=True):
        for s, p, x in edges:
            if p == label and reaches(x, path, goal, zero):
                yield s, x

    def joined(leaf, broad=False):
        links = passing(path="all", goal="goal", zero=False) if broad else passing()
        for s, x in links:
            for y in tails[s, leaf]:
                yield s, x, y

    anchor = "?x :via* :x0"
    via = "?i :edge ?x . ?i :leaf ?y . " + anchor
    both = " . ?y :reach+ :answer"
    yield case("forward", "?i :tag :active . ?i :edge ?x . " + anchor, "ix",
               ((s, x) for s, x in passing() if (s, "tag", "active") in edges))
    yield case("backward", ":catalog :member ?i . ?i :edge ?x . " + anchor, "ix",
               ((s, x) for s, x in passing() if ("catalog", "member", s) in edges))
    yield case("outer", via, "ixy", joined("leaf"))
    yield case("inner", "?i :peer ?y . ?i :edge ?x . :x0 ^(:via*) ?x", "ixy", joined("peer"))
    yield case("hidden", "?i :leaf ?y . ?i :edge/:via* :x0", "iy",
               ((s, y) for s, _, y in joined("leaf")))
    yield case("center", via + " . ?i :support+ :anchor", "ixy",
               ((s, x, y) for s, x, y in joined("leaf") if reaches(s, "support", "anchor")))
    yield case("miss", via.replace(":x0", ":absent"), "ixy",
               ((s, x, y) for s, x in passing(goal="absent") for y in tails[s, "leaf"]))
    for name, leaf, broad in [("double", "leaf", False), ("late", "leaf", True), ("wide", "wide", False)]:
        body = via.replace(":leaf", ":" + leaf)
        if broad:
            body = body.replace(anchor, "?x :all+ :goal")
        yield case(name, body + both, "ixy",
                   ((s, x, y) for s, x, y in joined(leaf, broad) if reaches(y, "reach", "answer")))
    small = "?i :seen :tag . ?i "
    yield case("broad", small + ":sample ?x . ?x :all+ :goal", "ix",
               ((s, x) for s, x in passing("sample", "all", "goal", False) if (s, "seen", "tag") in edges))
    yield case("hub", small + ":hub ?x . " + anchor, "ix",
               ((s, x) for s, x in passing("hub") if (s, "seen", "tag") in edges))


def coverage(results):
    for name, result in results.items():
        if name == "unfiltered":
            continue
        if ("strategy=path-star" in result["plan"]) == (name in {"broad", "hub"}):
            raise RuntimeError(f"unexpected path-star eligibility on {name}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    make = sub.add_parser("prepare")
    make.add_argument("directory", type=Path)
    make.add_argument("--binary", type=Path, required=True)
    make.add_argument("--items", type=int, default=16384)
    pressure_options(sub)
    args = parser.parse_args()
    if args.command == "prepare":
        if args.items < 3:
            parser.error("need at least three items")
        edges = graph(args.items)
        prepare_store(args.directory, args.binary, edges, cases(edges), items=args.items)
    else:
        guard = query("?i :edge ?x . ?i :wide ?y . ?x :via* :x0")
        pressure(args, guard=guard, recovery="outer", guard_bytes=lambda o: 3 * o["items"] * 24,
                 coverage=coverage)


if __name__ == "__main__":
    main()
