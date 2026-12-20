#!/usr/bin/env python3
"""Anchored path tests on wider stars with misleading first samples."""
import argparse
from collections import defaultdict
from itertools import product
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
    edges = {
        ("i00001", "edge", "x2"), ("x1", "ring", "x2"), ("x2", "ring", "x1"), ("x3", "ring", "x2"),
        ("i00002", "center", "root"), ("i00003", "center", "i00002"), ("v1", "pick", "yes"),
        ("w1", "finish", "ok"), ("w2", "finish", "w1"),
    }
    for i in range(items):
        s, x = f"i{i:05}", f"x{i}"
        edges.update([(s, "tag", "active"), ("catalog", "member", s), (s, "edge", x),
                      (x, "all", "goal"), ("i00001", "wide", f"w{i}")])
        # On the first center A looks cheaper than B, and late is absent.
        for p, count in [("a", 3 if i else 1), ("b", 2 if i else 3), ("late", 2 if i else 0)]:
            edges.update((s, p, f"v{j}") for j in range(count))
        if i < 1024:
            edges.add((s, "odd" if i % 2 else "even", "tag"))
        if i < 512:
            edges.update([(s, "sample", x), (s, "hub", "x1"), (s, "sa", "v0"), (s, "sb", "v1")])
    return edges


BASE = "?i :a ?a . ?i :b ?b . ?i :edge ?x . "
TEST = "?x :ring* :x1"
WIDE = BASE + "?i :wide ?w . " + TEST


def cases(edges):
    # Evaluate the endpoint condition and enumerate all independent leaf
    # choices in Python. No planner statistics or index IDs are required.
    links = defaultdict(list)
    for s, p, o in sorted(edges):
        links[s, p].append(o)

    def joined(spokes, edge="edge", path="ring", target="x1", zero=True):
        valid = reaches(edges, path, target, zero)
        for i, p, x in sorted(edges):
            if p == edge and x in valid:
                for values in product(*(links[i, role] for role in spokes)):
                    yield i, x, *values

    full = list(joined(["a", "b"]))
    poor = "?i :tag :active . " + BASE + TEST
    tagged = [row for row in full if "active" in links[row[0], "tag"]]
    yield case("poor", poor, "ixab", tagged)
    page = sorted(tagged, key=lambda r: (r[0], r[2], r[3], r[1]))[4:5]
    name, text, answer = case("slice", poor, "ixab", page)
    yield name, text.rstrip() + " ORDER BY ?i ?a ?b ?x OFFSET 4 LIMIT 1\n", answer
    yield case("jump", "?i :tag :active . ?i :late ?z . " + BASE + TEST, "ixabz",
               ((*r, z) for r in tagged for z in links[r[0], "late"]))
    yield case("inverse", ":catalog :member ?i . ?i :a ?a . ?i :edge ?x . :x1 ^(:ring*) ?x", "ixa",
               (r for r in joined(["a"]) if r[0] in links["catalog", "member"]))
    yield case("hidden", "?i :a ?a . ?i :b ?b . ?i :edge/:ring* :x1", "iab",
               ((i, a, b) for i, x, a, b in full))
    centers = reaches(edges, "center", "root", False)
    yield case("center", BASE + TEST + " . ?i :center+ :root", "ixab", (r for r in full if r[0] in centers))
    picked = reaches(edges, "pick", "yes", False)
    yield case("double", BASE + TEST + " . ?a (:pick|:missing)+ :yes", "ixab", (r for r in full if r[2] in picked))
    exits = reaches(edges, "finish", "ok", False)
    yield case("wide", WIDE + " . ?w (:finish|:missing)+ :ok", "ixabw",
               ((*r, w) for r in full for w in links[r[0], "wide"] if w in exits))
    yield case("miss", BASE + "?x :ring* :absent", "ixab", joined(["a", "b"], target="absent"))

    small = "?i :sa ?a . ?i :sb ?b . "
    yield case("broad", small + "?i :sample ?x . ?x :all+ :goal", "ixab",
               joined(["sa", "sb"], "sample", "all", "goal", False))
    yield case("hub", small + "?i :hub ?x . " + TEST, "ixab", joined(["sa", "sb"], "hub"))
    yield case("split", "?i :even :tag . ?i :odd :tag . " + BASE + TEST, "ixab",
               (r for r in full if "tag" in links[r[0], "even"] and "tag" in links[r[0], "odd"]))
    name, text, answer = case("bound", "VALUES ?i { :i00001 :i00001 } " + BASE + TEST, "ixab",
                              [r for r in full if r[0] == "i00001"] * 2)
    answer["head"]["vars"].append("outside")
    yield name, text.replace("SELECT *", "SELECT ?i ?x ?a ?b ?outside"), answer


def coverage(results):
    # The small disjoint split stays below the optimizer work gate even
    # with statistics. Its alternating centers exhaust the seek allowance.
    fallback = {"bound", "broad", "hub", "split"}
    if "strategy=greedy" not in results["split"]["plan"]:
        raise RuntimeError("split did not reach the greedy control")
    for name, result in results.items():
        if name == "unfiltered":
            continue
        if ("strategy=path-spokes" in result["plan"]) == (name in fallback):
            raise RuntimeError(f"unexpected path-spokes eligibility on {name}: {result['plan']}")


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
        if args.items < 4:
            parser.error("need at least four centers")
        edges = graph(args.items)
        prepare_store(args.directory, args.binary, edges, cases(edges), items=args.items)
    else:
        pressure(args, guard=query(WIDE), recovery="poor", guard_bytes=lambda o: 12 * o["items"] * 40,
                 coverage=coverage)


if __name__ == "__main__":
    main()
