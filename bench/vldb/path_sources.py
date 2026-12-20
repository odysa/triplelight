#!/usr/bin/env python3
"""Synthetic producer and nullable path joins with repeated ambiguous witnesses."""
import argparse
from collections import defaultdict
from pathlib import Path

if __package__:
    from .path_frontiers import case
    from .path_membership import prepare_store, reaches
    from .path_producers import pressure, pressure_options, query
else:
    from path_frontiers import case
    from path_membership import prepare_store, reaches
    from path_producers import pressure, pressure_options, query


def graph(items, width):
    edges = set()
    for i in range(items):
        owner = f"i{i}"
        edges.add((owner, "entry", "tag"))
        for j in range(width):
            x = f"s{i:03}_{j:02}"
            edges.update([(owner, "edge", x), (x, "all", "goal")])
            for k in range(2):
                edges.add((x, "via", f"dead{i}_{j}_{k}"))
            if i % 16 == 0 and j < 2:
                edges.add((x, "via", "bridge" if j == 0 else "second"))
    # Two keys, cycles, unequal route counts and a key that is also
    # a source. Each successful source has two distinct middle terms.
    edges.update([("bridge", "via", "first"), ("bridge", "via", "second"),
                  ("first", "finish", "goal"), ("second", "finish", "goal"),
                  ("first", "via", "bridge"), ("first", "via", "second"),
                  ("second", "via", "second"), ("second", "via", "first"),
                  ("i0", "edge", "first")])
    return edges


def cases(edges):
    owners = sorted(k for k, p, _ in edges if p == "entry")
    starts = sorted((k, x) for k, p, x in edges if p == "edge")
    neighbors = defaultdict(set)
    for x, p, y in edges:
        if p == "via":
            neighbors[x].add(y)

    def joined(predicate, once=False):
        accepted = reaches(edges, predicate, "goal", False)
        for i, source in starts:
            seen = {source}
            stack = [source]
            while stack:
                for y in neighbors[stack.pop()]:
                    if y not in seen:
                        seen.add(y)
                        if not once:
                            stack.append(y)
            for middle in sorted(seen & accepted):
                yield i, middle, source

    full = list(joined("finish"))
    body = "?i :edge ?x . ?x :via* ?m . ?m :finish+ :goal"
    yield case("connected", "?i :entry :tag . " + body, "imx", full)
    yield case("only", body, "imx", full)
    yield case("reverse", "?i :edge ?x . ?m (^:via)* ?x . ?m :finish+ :goal", "imx", full)
    yield case("link", "?i :edge ?x . ?x :via* ?m . ?m :finish :goal", "imx", full)
    yield case("optional", "?i :edge ?x . ?x :via? ?m . ?m :finish :goal", "imx", joined("finish", True))
    yield case("miss", "?i :edge ?x . ?x :via* ?m . ?m :absent+ :goal", "imx", [])
    yield case("control", "?i :edge ?x . ?x :via* ?m . ?m :all+ :goal", "imx", joined("all"))
    yield case("product", "?j :entry :tag . " + body, "ijmx",
               ((i, j, m, x) for i, m, x in full for j in owners))
    yield case("hidden", "?j :entry :tag . ?i :edge ?x . ?x :via*/:finish+ :goal", "ijx",
               ((i, j, x) for i, _, x in full for j in owners))


def coverage(results):
    for name, result in results.items():
        if name == "unfiltered":
            continue
        used = "strategy=path-sources" in result["plan"]
        if used == (name == "control"):
            raise RuntimeError(f"unexpected path-sources eligibility on {name}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    make = sub.add_parser("prepare")
    make.add_argument("directory", type=Path)
    make.add_argument("--binary", type=Path, required=True)
    make.add_argument("--items", type=int, default=64)
    make.add_argument("--width", type=int, default=12)
    pressure_options(sub)
    args = parser.parse_args()
    if args.command == "prepare":
        if args.items < 1 or args.width < 2:
            parser.error("need positive items and width >= 2")
        edges = graph(args.items, args.width)
        prepare_store(args.directory, args.binary, edges, cases(edges), items=args.items, width=args.width)
    else:
        guard = query("?j :entry :tag . ?i :edge ?x . ?x :via* ?m . ?m :all+ :goal")
        pressure(args, guard=guard, recovery="only", guard_bytes=lambda o: o["items"] ** 2 * o["width"] * 32,
                 coverage=coverage)


if __name__ == "__main__":
    main()
