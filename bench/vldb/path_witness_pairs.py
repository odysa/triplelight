#!/usr/bin/env python3
"""Synthetic sparse path witnesses, full producers, and fan-out controls."""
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


def graph(items):
    edges = set()
    for n in range(items):
        i, x = f"i{n}", f"x{n}"
        edges.add((i, "edge", x))
        edges.add((x, "all", "goal"))
        if n < items - items // 16:
            edges.add((i, "peer", f"y{n}"))
        if n < 1024:
            edges.update([(i, "flag", "active"), (i, "small", x), (i, "hub", "x0"),
                          (f"y{n}", "back", i)])
    # Several sources share an owner. The closure reaches two keys
    # through a cycle and duplicate routes. A key can itself be a source.
    edges.update([("i0", "edge", "x1"), ("i0", "edge", "x2"), ("i1", "edge", "a"),
                  ("i0", "peer", "y1"), ("i0", "peer", "y2"), ("i1", "peer", "y2"),
                  ("x0", "via", "a"), ("x0", "via", "b"), ("x1", "via", "a"),
                  ("x2", "via", "x1"), ("a", "via", "b"), ("b", "via", "a"),
                  ("a", "finish", "goal"), ("b", "finish", "goal")])
    # Both proofs have three labels. Only replay sees the dead edges.
    # The 512 producer rows permit 512 edge visits including propagation.
    edges.update((f"i{n}", "test", "a" if n == 0 else "branch" if n == 1 else f"no{n}")
                 for n in range(512))
    for link, width in [("near", 480), ("late", 600)]:
        edges.update([("branch", link, "a"), ("branch", link, "b")])
        edges.update(("branch", link, f"dead{n}") for n in range(width))
    return edges


def cases(edges):
    """Search forward from every candidate, then do ordinary bag joins."""
    relations = defaultdict(list)
    neighbors = defaultdict(set)
    for s, p, o in sorted(edges):
        relations[p].append((s, o))
        if p in {"via", "near", "late"}:
            neighbors[p, s].add(o)

    def middle(relation, suffix="finish", *, reverse=False, once=False, link="via"):
        accepted = reaches(edges, suffix, "goal", False)
        for s, o in relations[relation]:
            i, x = (o, s) if reverse else (s, o)
            seen, todo = {x}, [x]
            while todo:
                for y in neighbors.get((link, todo.pop()), ()):
                    if y not in seen:
                        seen.add(y)
                        if not once:
                            todo.append(y)
            for m in sorted(seen & accepted):
                yield i, m, x

    matches = list(middle("edge"))

    def joined(relation, reverse=False):
        leaves = defaultdict(list)
        for s, o in relations[relation]:
            i, y = (o, s) if reverse else (s, o)
            leaves[i].append(y)
        for i, m, x in matches:
            for y in leaves[i]:
                yield i, m, x, y

    path = " . ?x :via* ?m . ?m :finish+ :goal"
    pair = "?i :edge ?x"
    yield case("edge", pair + path, "imx", matches)
    yield case("subject", "?x :all ?i . ?m (^:via)* ?x . ?m :finish :goal", "imx",
               middle("all", reverse=True))
    yield case("both", pair + " . ?i :edge ?y" + path, "imxy", joined("edge"))
    yield case("peer", "?i :peer ?y . " + pair + path, "imxy", joined("peer"))
    yield case("hidden", "?i :peer ?y . ?i :edge/:via*/:finish+ :goal", "iy",
               ((i, y) for i, _, _, y in joined("peer")))
    yield case("reverse", "?y :back ?i . " + pair + path, "imxy", joined("back", True))
    yield case("disjoint", pair + " . ?i :all ?y" + path, "imxy", joined("all"))
    yield case("scalar", "?i :flag :active . " + pair + path, "imx",
               ((i, m, x) for i, m, x, y in joined("flag") if y == "active"))
    yield case("product", "?j :flag :active . " + pair + path, "ijmx",
               ((i, j, m, x) for j, tag in relations["flag"] if tag == "active" for i, m, x in matches))
    yield case("once", pair + " . ?x :via? ?m . ?m :finish :goal", "imx",
               middle("edge", once=True))
    yield case("small", "?i :small ?x" + path, "imx", middle("small"))
    for link in ("near", "late"):
        yield case(link, f"?i :test ?x . ?x :{link}* ?m . ?m :finish+ :goal", "imx",
                   middle("test", link=link))
    yield case("late_hidden", "?i :test ?x . ?x :late*/:finish+ :goal", "ix",
               ((i, x) for i, _, x in middle("test", link="late")))
    yield case("hub", "?i :hub ?x" + path, "imx", middle("hub"))
    yield case("broad", "?i :small ?x . ?x :via* ?m . ?m :all+ :goal", "imx",
               middle("small", "all"))


def coverage(results):
    for name, result in results.items():
        if name in {"unfiltered", "reverse"}:
            continue
        used = "strategy=path-source-probe" in result["plan"]
        if used != (name not in {"hub", "broad"}):
            raise RuntimeError(f"unexpected sparse witness probe on {name}")
        finished = "strategy=path-sources" in result["plan"]
        if used and finished != (name not in {"late", "late_hidden"}):
            raise RuntimeError(f"unexpected witness replay on {name}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    make = sub.add_parser("prepare")
    make.add_argument("directory", type=Path)
    make.add_argument("--binary", type=Path, required=True)
    make.add_argument("--items", type=int, default=36864)
    pressure_options(sub)
    args = parser.parse_args()
    if args.command == "prepare":
        if args.items < 3:
            parser.error("need at least three items")
        edges = graph(args.items)
        prepare_store(args.directory, args.binary, edges, cases(edges), items=args.items)
    else:
        guard = query("?i :edge ?x . ?i :edge ?y . ?x :via* ?m . ?m :all+ :goal")
        pressure(args, guard=guard, recovery="small", guard_bytes=lambda o: o["items"] * 32,
                 coverage=coverage)


if __name__ == "__main__":
    main()
