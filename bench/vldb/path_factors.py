#!/usr/bin/env python3
"""Check sparse path tests before crossing independent join components."""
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
    edges = {("i0", "peer", "y1"), ("x1", "via", "x0"), ("u0", "loop", "u0"),
             ("u0", "one", "tag")}
    for n in range(items):
        i, x, y, u = f"i{n}", f"x{n}", f"y{n}", f"u{n}"
        edges.update([(i, "edge", x), (i, "peer", y), (i, "tag", "active"), (i, "hub", "x0"),
                      (u, "entry", "tag"), (u, "pair", f"v{n}"), (x, "all", "goal"),
                      (y, "points", u), ("i0", "wide", f"w{n}")])
        if n < 31:
            edges.add((u, "few", "tag"))
        if n > 1:
            edges.add((i, "late", y))
    # A larger star with a singleton partner. The unfiltered left
    # interval alone can exceed a small budget in either planning mode.
    for n in range(48 * items + 2):
        edges.add((f"l{n}", "long", f"x{n}"))
        if n > 1:
            edges.add((f"l{n}", "gate", f"t{n}"))
    return edges


STAR = "?i :edge ?x . ?i :peer ?y . "
ANCHOR = " . ?x :via* :x0"
PARTNER = "?u :entry :tag"
GUARD = STAR + "?i :wide ?w . " + PARTNER + ANCHOR


def cases(edges):
    ordered = sorted(edges)
    links = defaultdict(list)
    tagged = defaultdict(list)
    for s, p, o in ordered:
        links[s, p].append(o)
        if o == "tag":
            tagged[p].append(s)

    def stars(leaf="peer", trigger="edge", path="via", target="x0"):
        accepted = reaches(edges, path, target, path == "via")
        for s, p, x in ordered:
            if p == trigger and x in accepted:
                for y in links[s, leaf]:
                    yield s, x, y

    full = list(stars())
    all_u = tagged["entry"]
    joined = [(*row, u) for row in full for u in all_u]
    yield case("star", STAR + PARTNER + ANCHOR, "ixyu", joined)
    yield case("outer", STAR + "?u :few :tag" + ANCHOR, "ixyu",
               ((*r, u) for u in tagged["few"] for r in full))
    pairs = [(u, v) for u, p, v in ordered if p == "pair"]
    yield case("pair", STAR + "?u :pair ?v" + ANCHOR, "ixyuv", ((*r, *pair) for r in full for pair in pairs))
    yield case("wide", STAR + "?i :tag :active . " + PARTNER + " . :x0 ^(:via*) ?x", "ixyu",
               (r for r in joined if "active" in links[r[0], "tag"]))
    name, text, answer = case("hidden", "?i :peer ?y . " + PARTNER + " . ?i :edge/:via* :x0", "iu",
                              ((i, u) for i, _, _, u in joined))
    yield name, text.replace("SELECT *", "SELECT ?i ?u"), answer
    name, text, answer = case("page", STAR + PARTNER + ANCHOR, "ixyu", sorted(joined)[2:5])
    yield name, text.rstrip() + " ORDER BY ?i ?x ?y ?u OFFSET 2 LIMIT 3\n", answer

    blocked = "?i :edge ?x . ?i :late ?y . "
    complex_factor = PARTNER + " . ?u :pair ?v"
    yield case("blocked", blocked + complex_factor + ANCHOR, "ixyuv",
               ((*r, u, v) for r in stars("late") for u, v in pairs if u in all_u))
    missing = reaches(edges, "via", "absent", False)
    yield case("absent", "?i :edge ?x . " + complex_factor + " . ?x :via+ :absent", "ixuv",
               ((i, x, u, v) for i, p, x in edges if p == "edge" and x in missing for u, v in pairs if u in all_u))
    large = "?i :long ?x . ?i :gate ?y . ?u :one :tag . ?x :via* "
    for name, target in [("gate", "x0"), ("single", "x2")]:
        yield case(name, large + ":" + target, "ixyu",
                   ((*r, u) for r in stars("gate", "long", "via", target) for u in tagged["one"]))
    yield case("repeated", STAR + "?u :loop ?u" + ANCHOR, "ixyu",
               ((*r, u) for r in full for u, p, v in edges if p == "loop" and u == v))
    yield case("shared", STAR + "?y :points ?u" + ANCHOR, "ixyu",
               ((*r, u) for r in full for u in links[r[2], "points"]))
    for name, trigger, path, target in [("broad", "edge", "all", "goal"), ("hub", "hub", "via", "x0")]:
        body = f"?i :{trigger} ?x . ?i :tag :active . ?u :one :tag" + (
            ANCHOR if path == "via" else " . ?x :all+ :goal")
        yield case(name, body, "ixu",
                   ((i, x, u) for i, x, v in stars("tag", trigger, path, target) if v == "active" for u in tagged["one"]))


def coverage(results):
    empty = {"blocked", "absent", "gate"}
    controls = {"hub", "broad", "repeated", "shared"}
    for name, row in results.items():
        if name == "unfiltered":
            continue
        expected = None if name in controls else ("path-factor-empty" if name in empty else "path-factor")
        observed = [tag for tag in row["plan"] if tag.startswith("strategy=path-factor")]
        if observed != ([] if expected is None else ["strategy=" + expected]):
            raise RuntimeError(f"unexpected factor plan for {name}: {row['plan']}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    make = sub.add_parser("prepare")
    make.add_argument("directory", type=Path)
    make.add_argument("--binary", type=Path, required=True)
    make.add_argument("--items", type=int, default=768)
    pressure_options(sub)
    args = parser.parse_args()
    if args.command == "prepare":
        if args.items < 3:
            parser.error("need at least three items")
        edges = graph(args.items)
        prepare_store(args.directory, args.binary, edges, cases(edges), items=args.items)
    else:
        pressure(args, guard=query(GUARD), recovery="outer", guard_bytes=lambda o: 2 * o["items"] ** 2 * 40,
                 coverage=coverage)


if __name__ == "__main__":
    main()
