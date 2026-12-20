#!/usr/bin/env python3
"""Independent factors and anchored path tests over a sparse edge domain."""
import argparse
from pathlib import Path

if __package__:
    from .path_frontiers import case
    from .path_membership import prepare_store, reaches
    from .path_producers import pressure, pressure_options, query
else:
    from path_frontiers import case
    from path_membership import prepare_store, reaches
    from path_producers import pressure, pressure_options, query


def graph(items, colors):
    edges = {("palette", "color", f"c{i}") for i in range(colors)}
    edges.update((f"m{i}", "mode", "active") for i in range(3))
    edges.add(("unit", "color", "c0"))
    for i in range(items):
        item, x = f"i{i}", f"x{i}"
        edges.update([(item, "edge", x), (x, "all", "goal")])
        if i < items // 2:
            edges.add(("pool", "member", item))
        if i < 512:
            edges.update([(item, "small", x), (item, "skew", "x0")])
    edges.update([("i0", "edge", "x1"), ("i0", "edge", "x2"),
                  ("x1", "via", "x0"), ("x2", "via", "x1"),
                  ("x2", "via", "x0"), ("x1", "via", "x2")])
    edges.update((x, "inverse", i) for i, p, x in list(edges) if p == "edge")
    return edges


def cases(edges):
    palette = sorted(x for s, p, x in edges if s == "palette" and p == "color")
    modes = sorted(s for s, p, x in edges if p == "mode" and x == "active")

    def selected(edge, path, target, zero=True):
        valid = reaches(edges, path, target, zero)
        return sorted((i, x) for i, p, x in edges if p == edge and x in valid)

    stars = selected("edge", "via", "x0")
    plus = selected("edge", "via", "x0", False)
    left = ":palette :color ?c . "
    body = "?i :edge ?x . ?x :via* :x0"
    yield case("object", left + body, "cix", ((c, i, x) for c in palette for i, x in stars))
    yield case("subject", left + "?x :inverse ?i . :x0 (^:via)+ ?x", "cix",
               ((c, i, x) for c in palette for i, x in plus))
    yield case("hidden", left + "?i :edge/:via* :x0", "ci", ((c, i) for c in palette for i, _ in stars))
    yield case("three", left + "?m :mode :active . " + body, "cmix",
               ((c, m, i, x) for c in palette for m in modes for i, x in stars))
    missing = selected("edge", "via", "absent")
    members = sorted(x for s, p, x in edges if s == "pool" and p == "member")
    yield case("miss", left + ":pool :member ?j . ?i :edge ?x . ?x :via* :absent", "cjix",
               ((c, j, i, x) for i, x in missing for c in palette for j in members))

    # Broad closure and high-degree survivors should stay on the normal
    # selection path. Limit their projected cardinalities independently.
    unit = ":unit :color ?c . "
    yield case("broad", unit + "?i :small ?x . ?x :all+ :goal", "cix",
               (("c0", i, x) for i, x in selected("small", "all", "goal", False)))
    yield case("skew", unit + "?i :skew ?x . ?x :via* :x0", "cix",
               (("c0", i, x) for i, x in selected("skew", "via", "x0")))


def coverage(results):
    for name, result in results.items():
        if name == "unfiltered":
            continue
        if ("strategy=path-product" in result["plan"]) == (name in {"skew", "broad"}):
            raise RuntimeError(f"unexpected path-product eligibility on {name}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    make = sub.add_parser("prepare")
    make.add_argument("directory", type=Path)
    make.add_argument("--binary", type=Path, required=True)
    make.add_argument("--items", type=int, default=8192)
    make.add_argument("--colors", type=int, default=32)
    pressure_options(sub)
    args = parser.parse_args()
    if args.command == "prepare":
        if args.items < 3 or args.colors < 1:
            parser.error("need at least three items and a positive color count")
        edges = graph(args.items, args.colors)
        prepare_store(args.directory, args.binary, edges, cases(edges), items=args.items, colors=args.colors)
    else:
        guard = query(":palette :color ?c . ?i :edge ?x . ?x :all+ :goal")
        pressure(args, guard=guard, recovery="object", guard_bytes=lambda o: (o["items"] + 2) * o["colors"] * 24,
                 coverage=coverage)


if __name__ == "__main__":
    main()
