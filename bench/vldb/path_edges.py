#!/usr/bin/env python3
"""Ordered projected edge semijoins against sparse and broad path domains."""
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


def graph(items):
    edges = {("x0", "ring", "x1"), ("x1", "ring", "x0"), ("x0", "ring", "x0")}
    for i in range(items):
        owner = f"i{i}"
        for j in range(10):
            key = f"x{(i + j) % 128}"
            edges.add((owner, "edge", key))
            edges.add((key, "owner", owner))
        edges.add((f"outside{i}", "wide", "goal"))
    for i in range(128):
        key = f"x{i}"
        edges.add((key, "all", "goal"))
        if i < 48:
            edges.add((key, "dense", "goal"))
        if i < 2:
            edges.add((key, "wide", "goal"))
    return edges


def cases(edges):
    pairs = sorted((i, x) for i, p, x in edges if p == "edge")

    def answers(link, goal, zero=False):
        allowed = reaches(edges, link, goal, zero)
        return [(i, x) for i, x in pairs if x in allowed]

    def select(name, body, columns, rows, projection):
        key, text, answer = case(name, body, columns, rows)
        return key, text.replace("SELECT *", "SELECT " + projection), answer

    sparse = answers("ring", "x0", True)
    dense = answers("dense", "goal")
    body = "?i :edge ?x . ?x :ring* :x0"
    yield case("probe", body, "ix", sparse)
    yield select("flip", body, "xi", ((x, i) for i, x in sparse), "?x ?i")
    yield case("hidden", "?i :edge/:ring* :x0", "i", ((i,) for i, _ in sparse))
    yield select("objects", body, "x", ((x,) for _, x in sparse), "?x")
    yield case("miss", "?i :edge ?x . ?x :ring+ :absent", "ix", answers("ring", "absent"))
    yield case("scan", "?i :edge ?x . ?x :dense+ :goal", "ix", dense)
    yield case("subject", "?x :owner ?i . :goal ^(:dense+) ?x", "ix", dense)
    yield case("witness", "?i :edge/:dense+ :goal", "i", ((i,) for i, _ in dense))
    yield case("column", "?i :edge/:all+ :goal", "i", ((i,) for i, _ in answers("all", "goal")))
    wide = answers("wide", "goal")
    yield select("broad", "?i :edge ?x . ?x :wide+ :goal", "xi", ((x, i) for i, x in wide), "?x ?i")
    # A computed projection and an optional single hop use ordinary rows.
    yield select("alias", body, "jx", sparse, "(?i AS ?j) ?x")
    yield case("step", "?i :edge ?x . ?x :ring? :x0", "ix",
               ((i, x) for i, x in pairs if x == "x0" or (x, "ring", "x0") in edges))


def coverage(results):
    for name, result in results.items():
        if name == "unfiltered":
            continue
        plan = result["plan"]
        if name == "broad":
            expected = "access=path-membership"
        else:
            expected = "strategy=path-scan" if name in {"scan", "witness", "column"} else "strategy=path-probe"
        compact = [part for part in plan if part.startswith(("edge_ids=", "edge_bytes="))]
        width = 1 if name in {"objects", "hidden", "witness", "column"} else 2
        size = 8 if name in {"hidden", "witness", "column"} else 16
        required = [] if name in {"alias", "broad", "step"} else [f"edge_ids={width}", f"edge_bytes={size}"]
        if expected not in plan or compact != required:
            raise RuntimeError(f"unexpected edge access or projection on {name}: {plan}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    make = sub.add_parser("prepare")
    make.add_argument("directory", type=Path)
    make.add_argument("--binary", type=Path, required=True)
    make.add_argument("--items", type=int, default=8192)
    pressure_options(sub)
    args = parser.parse_args()
    if args.command == "prepare":
        if args.items < 1:
            parser.error("need positive items")
        edges = graph(args.items)
        prepare_store(args.directory, args.binary, edges, cases(edges), items=args.items)
    else:
        guard = query("?i :edge ?x . ?x :all+ :goal")
        pressure(args, guard=guard, recovery="probe", guard_bytes=lambda o: o["items"] * 10 * 16,
                 coverage=coverage)


if __name__ == "__main__":
    main()
