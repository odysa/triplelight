#!/usr/bin/env python3
"""Build anchored path chains and validate complete typed result multisets."""
import argparse
from collections import defaultdict
import hashlib
import json
from pathlib import Path
import subprocess

from modes import sha256
from products import digest
from run_queries import load_queries

PREFIX = "PREFIX : <urn:> SELECT "
CASES = [
    ("one", ":p*", ":one", 5000, "sk"),
    ("many", ":p*", ":q*", 5000, "sk"),
    ("cycle", ":p*", ":q+", 5000, "sk"),
    ("optional", ":p?", ":q?", 5000, "sk"),
    ("inverse", "(^:p)*", ":q*", 5000, "sk"),
    ("inverse-once", "(^:p)?", ":q*", 5000, "sk"),
    ("absent", ":missing*", ":q*", 5000, "sk"),
    ("leaf", ":p*", ":q*", 4095, "sk"),
    ("miss", ":p*", ":q+", 4095, "sk"),
    ("hidden", ":p*", ":q*", 5000, "s"),
    ("positive-control", ":p+", ":q*", 5000, "sk"),
]


def edges(noise):
    # A tree with a diamond, a two-node cycle, a loop, and object-only nodes.
    for i in range(1, 4096):
        yield i, "p", (i - 1) // 4
    for a, b in [(1, 5), (5, 6), (5, 5), (6, 9), (9, 5), (91, 4500)]:
        yield a, "p", b
    for a, b in [(0, 5000), (1, 0), (1, 2), (2, 1), (5, 5000), (9, 1), (4500, 2)]:
        yield a, "q", b
    yield 6, "one", 5000
    for i in range(noise):
        yield 10000 + i, "unrelated", 10000 + noise + i


def ends(adj, start, op):
    """Enumerate distinct endpoints, including a cyclic return for '+'."""
    if op == "":
        return set(adj.get(start, ()))
    seen = {start} if op != "+" else set()
    todo = list(adj.get(start, ()))
    while todo:
        x = todo.pop()
        if x not in seen:
            seen.add(x)
            if op != "?":
                todo.extend(adj.get(x, ()))
    return seen


def generate(noise):
    graph = list(edges(noise))
    domain = {x for s, _, o in graph for x in (s, o)}
    p, inv = defaultdict(list), defaultdict(list)
    q = defaultdict(lambda: defaultdict(list))
    for s, label, o in graph:
        if label == "p":
            p[s].append(o)
            inv[o].append(s)
        q[label][o].append(s)
    for name, first, last, end, cols in CASES:
        right = last[1:].rstrip("*+?")
        keys = ends(q[right], end, last[1 + len(right):])
        relation = inv if "^" in first else {} if first.startswith(":missing") else p
        # Always enumerate the unanchored first expression in the forward
        # direction. A source contributes once per distinct intermediate ID.
        pairs = [(x, k) for x in domain for k in ends(relation, x, first[-1]) if k in keys]
        if cols == "s":
            text = f"?s WHERE {{ ?s {first}/{last} :v{end} }}"
            pairs = [(x,) for x, _ in pairs]
        else:
            text = f"?s ?k WHERE {{ ?s {first} ?k . ?k {last} :v{end} }}"
        yield name, PREFIX + text + "\n", digest(cols, pairs)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("work", type=Path)
    parser.add_argument("--noise", type=int, default=16384)
    parser.add_argument("--binary", type=Path)
    parser.add_argument("--check", type=Path)
    args = parser.parse_args()
    if args.noise < 0:
        parser.error("negative noise")
    source = args.work / "data.nt"
    queries = args.work / "queries"
    expected = list(generate(args.noise))
    if args.check is not None:
        data = json.loads(args.check.read_text())
        if dict(load_queries(str(queries))) != {k: text for k, text, _ in expected}:
            raise ValueError("query inputs changed")
        if data["query_sha256"] != {k: hashlib.sha256(t.encode()).hexdigest() for k, t, _ in expected}:
            raise ValueError("report has different query bytes")
        if {k: v["answer"] for k, v in data["queries"].items()} != {k: a for k, _, a in expected}:
            raise ValueError("typed bag mismatch")
        print(f"{len(expected)} full bags match")
        return
    queries.mkdir(parents=True)
    with source.open("x") as f:
        for x, p, y in edges(args.noise):
            f.write(f"<urn:v{x}> <urn:{p}> <urn:v{y}> .\n")
    for name, text, _ in expected:
        (queries / f"{name}.rq").write_text(text)
    oracle = dict(noise=args.noise, data_sha256=sha256(source), answers={k: a for k, _, a in expected})
    (args.work / "oracle.json").write_text(json.dumps(oracle, indent=2) + "\n")
    if args.binary:
        subprocess.run([args.binary, "build-disk", source, args.work / "store", "--build-external"], check=True)


if __name__ == "__main__":
    main()
