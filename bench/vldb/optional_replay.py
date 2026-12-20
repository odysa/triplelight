#!/usr/bin/env python3
"""Check repeated OPTIONAL groups, irregular input periods and unrelated left payloads."""
import argparse
import json
from pathlib import Path

if __package__:
    from .optional_column import build_suite, digest, run_pressure
else:
    from optional_column import build_suite, digest, run_pressure


KEYS = 64
ROWS = 512
LEFT = "?tag :kind :tag . ?k :type :key ."
HIT = "?k :p ?x . ?x :allowed :yes"
CHAIN = "?k :p ?x . ?x :q ?y"


def edges():
    for i in range(ROWS):
        yield f"r{i}", "kind", "item"
    for i in range(128):
        yield f"t{i}", "kind", "tag"
        yield f"u{i}", "favorite", f"v{i}"
        yield f"u{i}", "allowed", "yes"
    for i in range(KEYS):
        yield f"k{i}", "type", "key"
        yield f"k{i}", "p", f"x{i}"
        if i % 4:
            yield f"x{i}", "allowed", "yes"
        for j in range(i % 4):
            yield f"x{i}", "q", f"y{j}"
    # A nonrepeating control with the same number of left rows.
    for i in range(KEYS * 128):
        yield f"d{i}", "type", "different"
        yield f"d{i}", "p", f"x{i % KEYS}"


def chain(i):
    return [(f"x{i}", f"y{j}") for j in range(i % 4)] or [(None, None)]


def cases():
    seeds = [(f"t{j}", i) for j in range(128) for i in range(KEYS)]
    for name, rhs in (("hit", HIT), ("swapped", "?x :allowed :yes . ?k :p ?x")):
        yield name, ["tag", "k", "x"], LEFT + " OPTIONAL { " + rhs + " }", (
            (tag, f"k{i}", f"x{i}" if i % 4 else None) for tag, i in seeds)
    yield "chain", ["tag", "k", "x", "y"], LEFT + " OPTIONAL { " + CHAIN + " }", (
        (tag, f"k{i}", x, y) for tag, i in seeds for x, y in chain(i))
    yield "hidden", ["k"], LEFT + " OPTIONAL { ?k :p _:t . _:t :q ?y }", (
        (f"k{i}",) for _, i in seeds for _ in chain(i))
    yield "payload", ["tag", "k", "x"], LEFT + " OPTIONAL { ?k :p ?x . ?x :q ?y . ?x :allowed :yes }", (
        (tag, f"k{i}", x) for tag, i in seeds for x, _ in chain(i))
    yield "independent", ["r", "x", "y"], "?r :kind :item . OPTIONAL { ?x :favorite ?y . ?x :allowed :yes }", (
        (f"r{i}", f"u{j}", f"v{j}") for i in range(ROWS) for j in range(128))
    # A false initial period, late misses and all the different kinds of
    # partial mappings have to pass through the same projection check.
    partial = [(i % KEYS, None if i % 3 else f"x{i % KEYS}") for i in range(KEYS)]
    partial[1] = partial[0]
    partial[2] = (15, "absent")
    values = " ".join(f"(:k{i} :{x})" if x else f"(:k{i} UNDEF)" for i, x in partial)
    query = "?tag :kind :tag . VALUES (?k ?x) { " + values + " } OPTIONAL { " + CHAIN + " }"
    yield "partial", ["tag", "k", "x", "y"], query, (
        (f"t{j}", f"k{i}", bound or x, y)
        for j in range(128) for i, bound in partial
        for x, y in ([(None, None)] if bound == "absent" else chain(i)))
    yield "filtered", ["tag", "k", "x", "y"], LEFT + " OPTIONAL { " + CHAIN + " FILTER(?y = :y1) }", (
        (tag, f"k{i}", f"x{i}" if i % 4 >= 2 else None, "y1" if i % 4 >= 2 else None)
        for tag, i in seeds)
    direct = "?k :type :different ."
    yield "different", ["k", "x"], direct + " OPTIONAL { " + HIT + " }", (
        (f"d{i}", f"x{i % KEYS}" if i % 4 else None) for i in range(128 * KEYS))
    yield "bound", ["k", "x"], direct + " ?k :p ?x . OPTIONAL { ?k :p ?x }", (
        (f"d{i}", f"x{i % KEYS}") for i in range(128 * KEYS))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    make = sub.add_parser("prepare")
    make.add_argument("directory", type=Path)
    test = sub.add_parser("pressure")
    test.add_argument("report", type=Path)
    test.add_argument("--directory", type=Path, required=True)
    test.add_argument("--baseline", type=Path, required=True)
    test.add_argument("--runs", type=int, default=6)
    for cmd in [make, test]:
        cmd.add_argument("--binary", type=Path, required=True)
    args = parser.parse_args()
    if args.command == "prepare":
        build_suite(args.directory, args.binary, edges(), cases())
    else:
        oracle = json.loads((args.directory / "oracle.json").read_text())
        if args.runs < 1 or digest(args.directory / "store" / "MANIFEST") != oracle["manifest_sha256"]:
            parser.error("need a positive trial count and the prepared store")
        patterns = ["?x :favorite ?y . ?x :allowed :yes", "?x :allowed :yes . ?x :favorite ?y"]
        run_pressure(args, oracle, "?r :kind :item .", patterns, "r x y", ROWS * 128)


if __name__ == "__main__":
    main()
