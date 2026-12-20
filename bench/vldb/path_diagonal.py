#!/usr/bin/env python3
"""Directed cycle and graph-domain controls with an independent DFS oracle."""
import argparse
from collections import defaultdict
from pathlib import Path

if __package__:
    from .path_membership import iri, prepare_store
    from .path_producers import pressure, pressure_options, query
else:
    from path_membership import iri, prepare_store
    from path_producers import pressure, pressure_options, query


def graph(items, width):
    edges = set()
    for i in range(items):
        x = f"v{i}"
        edges.add((x, "ring", f"v{(i+1) % items}"))
        edges.add((x, "chain", f"v{i+1}"))
        edges.add((x, "loops", x))
        edges.add((x, "sinks", f"sink{i}"))
        edges.add((x, "mixed", f"v{i+1}"))
        if i % 13 == 0:
            # Feed a cycle from a source-only node. Its ID can determine
            # the inverse path's first-occurrence order.
            edges.add((f"feed{i}", "mixed", x))
            edges.add((x, "mixed", x))
        elif i % 13 == 9:
            edges.add((x, "mixed", f"v{i-5}"))
    for i in range(width):
        for j in range(width):
            if i != j:
                edges.add((f"v{i}", "dense", f"v{j}"))
    return edges


def cycles(edges, predicate):
    """Fresh reachability from each outgoing ID. Include only positive walks."""
    outgoing = defaultdict(set)
    for x, p, y in edges:
        if p == predicate:
            outgoing[x].add(y)
    for start, neighbors in outgoing.items():
        stack = list(neighbors)
        seen = set()
        while stack:
            x = stack.pop()
            if x == start:
                yield x
                break
            if x not in seen:
                seen.add(x)
                stack.extend(outgoing.get(x, ()))


def cases(edges):
    domain = {v for s, _, o in edges for v in (s, o)}

    def case(name, path, expected):
        rows = [{"x": iri(x)} for x in sorted(expected)]
        answer = {"head": {"vars": ["x"]}, "results": {"bindings": rows}}
        return name, query(f"?x {path} ?x"), answer

    for p in ("ring", "chain", "dense", "mixed", "loops", "sinks", "absent"):
        found = list(cycles(edges, p))
        yield case(p, f":{p}+", found)
        if p in ("ring", "mixed"):
            yield case(p + "_inverse", f"(^:{p})+", found)
    yield case("star", ":ring*", domain)
    yield case("unknown", ":absent?", domain)
    yield case("nullable", "(:chain|:loops)*", domain)


def check_coverage(results):
    for name in ("ring", "mixed_inverse", "sinks", "loops", "star", "nullable"):
        plan = "path-identity" if name in ("star", "nullable") else "path-cycles"
        if f"strategy={plan}" not in results[name]["plan"]:
            raise RuntimeError(f"expected {plan} on {name}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    make = sub.add_parser("prepare")
    make.add_argument("directory", type=Path)
    make.add_argument("--binary", type=Path, required=True)
    make.add_argument("--items", type=int, default=320)
    make.add_argument("--width", type=int, default=32)
    pressure_options(sub)
    args = parser.parse_args()
    if args.command == "prepare":
        if not 2 <= args.width <= args.items:
            parser.error("need 2 <= width <= items")
        edges = graph(args.items, args.width)
        prepare_store(args.directory, args.binary, edges, cases(edges), items=args.items, width=args.width)
    else:
        # Every pair in the ring has a positive witness. Two visible columns.
        pressure(args, guard=query("?x :ring+ ?y"), recovery="loops",
                 guard_bytes=lambda o: o["items"] ** 2 * 16, coverage=check_coverage)


if __name__ == "__main__":
    main()
