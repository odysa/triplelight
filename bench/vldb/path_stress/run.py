#!/usr/bin/env python3
"""Generate synthetic property paths, time them with modes.py, and check typed answers."""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import subprocess
import sys

BENCH = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BENCH))
from run_queries import canonical

NS = "urn:path:"
INTEGER = "http://www.w3.org/2001/XMLSchema#integer"


def graph(file, items):
    """Write unique RDF edges and retain just the small hierarchy and category degrees."""
    parents, children = defaultdict(set), defaultdict(set)
    categories = Counter()
    rare = Counter()
    digest = hashlib.sha256()

    def add(s, p, o):
        row = f"<{NS}{s}> <{NS}{p}> <{NS}{o}> .\n".encode()
        file.write(row)
        digest.update(row)

    def relation(c, parent):
        add(f"C{c}", "up", f"C{parent}")
        add(f"C{parent}", "down", f"C{c}")
        parents[c].add(parent)
        children[parent].add(c)

    for c in range(1, 4096):
        relation(c, (c - 1) // 4)
    for c in range(4096, 4112):
        relation(c, 4096 + (c + 1) % 16)
    for i in range(items):
        item = f"I{i}"
        first = (i * 1741) % 4112
        if i % 4000 == 0:
            add(item, "rare", f"C{first}")
            rare[first] += 1
        keys = {first}
        if i % 5 == 0:
            keys.add((i * 661 + 369) % 4112)
        for c in sorted(keys):
            add(item, "cat", f"C{c}")
            add(f"C{c}", "contains", item)
            categories[c] += 1
        if i < 40000:
            add("A", "fan", item)
        if i < 720:
            add(item, "next", f"I{i + 1}")
    return digest.hexdigest(), parents, children, categories, rare


def reachable(edges, start, op):
    """Independent set closure, preserving a nonempty return to the start for +."""
    result = set() if op == "+" else {start}
    frontier = set(edges.get(start, ()))
    while frontier:
        result.update(frontier)
        if op == "?":
            break
        frontier = {y for x in frontier for y in edges.get(x, ())} - result
    return result


def queries(directory, parents, children, categories, rare, *, joined_items=None):
    expected = {}
    directory.mkdir()

    def case(name, text, variable, terms):
        (directory / f"{name}.rq").write_text(f"PREFIX : <{NS}> SELECT {text}\n")
        result = {"head": {"vars": [variable]}, "results": {"bindings": [{variable: t} for t in terms]}}
        expected[name] = canonical(json.dumps(result).encode(), False)

    def count(name, pattern, n):
        case(name, "(COUNT(*) AS ?n) WHERE { " + pattern + " }", "n",
             [{"type": "literal", "datatype": INTEGER, "value": str(n)}])

    # Score each intermediate category once per matching item edge. Two
    # qualifying categories of a single item are distinct join witnesses.
    for name, root, op in [
        ("leaf", 3501, "*"), ("small", 119, "*"), ("middle", 13, "*"),
        ("dense", 0, "*"), ("cycle", 4096, "+"), ("missing", 9999, "*"),
        ("positive", 119, "+"), ("optional", 119, "?"),
    ]:
        keys = reachable(children, root, op)
        count(name, f"?item :cat/:up{op} :C{root}", sum(categories[x] for x in keys))
        if name in ("small", "dense"):
            count(f"forward-{name}", f"?item :cat ?c . :C{root} :down* ?c",
                  sum(categories[x] for x in keys))
    count("subject", "?c :contains ?item . ?c :up* :C119",
          sum(categories[x] for x in reachable(children, 119, "*")))
    count("tiny", "?item :rare/:up* :C0", sum(rare[x] for x in reachable(children, 0, "*")))
    count("direct", ":C3501 :up* ?c", len(reachable(parents, 3501, "*")))

    def prefix(name, pattern, values):
        case(name, "?x WHERE { " + pattern + " } OFFSET 5 LIMIT 17", "x",
             [{"type": "uri", "value": NS + x} for x in values])

    # Every legal fan prefix projects to the same typed bag, independent
    # of dictionary order. The chain has exactly one successor per step.
    prefix("fan", "?x :fan+ ?y", ["A"] * 17)
    prefix("inverse-fan", "?y (^:fan)+ ?x", ["A"] * 17)
    prefix("chain", ":I0 :next+ ?x", [f"I{i}" for i in range(6, 23)])
    if joined_items is not None:
        # C3501 is a leaf, so projected category terms are identical.
        # The fan selects only items I0 through I39999. Both endpoints of
        # this chain are in that range, giving at least 22 matching edges.
        rows = max(0, min(17, categories[3501] - 5))
        prefix("joined-subject", "?x :contains ?item . ?x :up* :C3501", ["C3501"] * rows)
        for name, end in [("joined-merge", 48), ("joined-scan", 719)]:
            anchor = min(end, joined_items)
            prefix(name, f"?x :fan ?item . ?item :next* :I{anchor}", ["A"] * 17)
    return expected


def check(expected, measured):
    if set(expected) != set(measured):
        raise ValueError("expected and measured query sets differ")
    for name, answer in expected.items():
        if answer != measured[name]["answer"]:
            raise ValueError(f"{name}: expected {answer}, got {measured[name]['answer']}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work", type=Path, help="new output directory")
    parser.add_argument("--items", type=int, default=240000)
    parser.add_argument("--release", type=Path, default=Path("target/release"))
    parser.add_argument("--baseline", type=Path, help="optional second release, runs in ABBA order")
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument("--modes", nargs="+", choices=("http", "owned", "ids"), default=["http", "ids"])
    parser.add_argument("--generate-only", action="store_true")
    parser.add_argument("--joined-slices", action="store_true", help="also test LIMIT over anchored joins")
    args = parser.parse_args()
    if args.items < 22 or args.runs < 1 or len(set(args.modes)) != len(args.modes):
        parser.error("need at least 22 items, positive runs, and distinct modes")
    work = args.work
    work.mkdir(parents=True)
    rdf, suite, store = work / "data.nt", work / "queries", work / "store"
    with rdf.open("wb") as file:
        sha, parents, children, categories, rare = graph(file, args.items)
    answers = queries(suite, parents, children, categories, rare,
                      joined_items=args.items if args.joined_slices else None)
    oracle = {"items": args.items, "rdf_sha256": sha, "answers": answers}
    (work / "oracle.json").write_text(json.dumps(oracle, indent=2) + "\n")
    if args.generate_only:
        return
    builder = (args.baseline or args.release) / "triplelight"
    subprocess.run([builder, "build-disk", rdf, store, "--parallel-load=1",
                    "--orders=4", "--build-external"], check=True)
    report = work / "modes.json"
    cmd = [sys.executable, BENCH / "modes.py", suite, store, report, "--release", args.release,
           "--runs", str(args.runs), "--modes", *args.modes]
    if args.baseline:
        cmd.extend(["--baseline", args.baseline])
    subprocess.run(cmd, check=True)
    check(answers, json.loads(report.read_text())["queries"])
    print(f"checked {len(answers)} typed results against the independent oracle")


if __name__ == "__main__":
    main()
