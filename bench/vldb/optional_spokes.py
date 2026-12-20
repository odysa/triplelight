#!/usr/bin/env python3
"""Independent bag checks for two-leaf OPTIONAL groups and fully bound conjunctions."""
import argparse
import json
from pathlib import Path

if __package__:
    from .optional_column import build_suite, digest, run_pressure
else:
    from optional_column import build_suite, digest, run_pressure


def edges(items):
    for i in range(items):
        k = f"r{i}"
        yield k, "kind", "item"
        yield k, "a", "x0"
        yield "x0", "ra", k
        if i % 64 == 0:
            yield k, "sparse", "y0"
            yield "y0", "reverse", k
        if i % 4 == 0:
            yield k, "dense", "y1"
        if i % 16 == 0:
            for x in ["x0", "x1"]:
                yield k, "two", x
            for y in ["y0", "y1", "y2"]:
                yield k, "three", y
        if i % 2 == 0:
            yield k, "self", k
    # Both predicates have data, but their key sets never overlap.
    yield "outside", "miss", "y0"
    for i in range(512):
        yield "anchor", "p", f"u{i}"
        yield f"u{i}", "q", "anchor"


LEFT = "?k :kind :item ."
PAIR = "?k :a ?x . ?k :sparse ?y"


def cases(items):
    def matched(i, stride, y):
        return ("x0", y) if i % stride == 0 else (None, None)

    for name, pattern, stride, y in [
        ("forward", PAIR, 64, "y0"),
        ("sparse_first", "?k :sparse ?y . ?k :a ?x", 64, "y0"),
        ("reverse", "?x :ra ?k . ?y :reverse ?k", 64, "y0"),
        ("mixed", "?k :a ?x . ?y :reverse ?k", 64, "y0"),
        ("dense", "?k :a ?x . ?k :dense ?y", 4, "y1"),
        ("complete", "?k :a ?x . ?k :a ?y", 1, "x0"),
        ("filter_control", PAIR + " FILTER (!BOUND(?unused))", 64, "y0"),
    ]:
        rows = ((f"r{i}", *matched(i, stride, y)) for i in range(items))
        yield name, ["k", "x", "y"], LEFT + " OPTIONAL { " + pattern + " }", rows

    for name, first, second in [("two_three", "two", "three"), ("three_two", "three", "two")]:
        pattern = "?k :" + first + " ?x . ?k :" + second + " ?y"
        cells = [(x, y) if first == "two" else (y, x)
                 for x in ("x0", "x1") for y in ("y0", "y1", "y2")]
        yield name, ["k", "x", "y"], LEFT + " OPTIONAL { " + pattern + " }", (
            (f"r{i}", x, y) for i in range(items)
            for x, y in (cells if i % 16 == 0 else [(None, None)]))

    yield "miss", ["k", "x", "y"], LEFT + " OPTIONAL { ?k :a ?x . ?k :miss ?y }", (
        (f"r{i}", None, None) for i in range(items))
    yield "fixed", ["k"], LEFT + " OPTIONAL { ?k :self ?k . ?k :kind :item }", (
        (f"r{i}",) for i in range(items))
    yield "duplicate", ["k", "x", "y"], LEFT + " VALUES ?tag { :u :u } OPTIONAL { " + PAIR + " }", (
        (f"r{i}", *matched(i, 64, "y0")) for i in range(items) for _ in range(2))
    yield "partial_control", ["k", "x", "y"], LEFT + " VALUES ?x { :x1 UNDEF } OPTIONAL { " + PAIR + " }", (
        (f"r{i}", x, y) for i in range(items) for x, y in [("x1", None), matched(i, 64, "y0")])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    make = sub.add_parser("prepare")
    make.add_argument("directory", type=Path)
    make.add_argument("--items", type=int, default=65_536)
    test = sub.add_parser("pressure")
    test.add_argument("report", type=Path)
    test.add_argument("--directory", type=Path, required=True)
    test.add_argument("--baseline", type=Path, required=True)
    test.add_argument("--runs", type=int, default=6)
    for cmd in [make, test]:
        cmd.add_argument("--binary", type=Path, required=True)
    args = parser.parse_args()
    if args.command == "prepare":
        if args.items < 1:
            parser.error("need at least one seed")
        build_suite(args.directory, args.binary, edges(args.items), cases(args.items), items=args.items)
    else:
        oracle = json.loads((args.directory / "oracle.json").read_text())
        if args.runs < 1 or digest(args.directory / "store" / "MANIFEST") != oracle["manifest_sha256"]:
            parser.error("need a positive trial count and the prepared store")
        patterns = ["?k :p ?x . ?y :q ?k", "?y :q ?k . ?k :p ?x"]
        run_pressure(args, oracle, "VALUES ?k { :anchor }", patterns, "k x y", 512 * 512)


if __name__ == "__main__":
    main()
