"""Inspect pinned WDBench shapes without exporting query text."""

from collections import defaultdict
import itertools
from pathlib import Path
import re
import sys

sys.path.insert(0, sys.argv[1])
import importlib

cases = importlib.import_module("prepare").cases


def triples(query):
    body = query.removeprefix(b"SELECT * WHERE { ").removesuffix(b" }")
    triple = re.compile(
        rb"\s*(<[^>]+>|\?x\d+)\s+(<[^>]+>|\?x\d+)\s+(<[^>]+>|\?x\d+)\s*\.\s*"
    )
    result = []
    while body.strip():
        m = triple.match(body)
        if not m:
            raise ValueError("unrecognized BGP")
        result.append(m.groups())
        body = body[m.end() :]
    return result


def var(x):
    return x.startswith(b"?")


all_cases = list(cases(Path(sys.argv[2]), "full"))
assert len(all_cases) == 2658
groups = {name: defaultdict(set) for name in ("pair", "chain", "exact")}
tested = 0
for c in all_cases:
    if c.category != "multiple_bgps":
        continue
    tested += 1
    ts = triples(c.query)
    for (s, p, x), (v, g, o) in itertools.permutations(ts, 2):
        if s != v or s == x or not var(s) or not var(x) or any(map(var, (p, g, o))):
            continue
        sig = (p, g, o)
        groups["pair"][sig].add(c.number)
        if any(u == x and not var(q) and var(y) and y not in (s, x) for u, q, y in ts):
            groups["chain"][sig].add(c.number)
            if len(ts) == 3:
                groups["exact"][sig].add(c.number)
print("corpus", len(all_cases), "multiple_bgps", tested)
for shape, counts in groups.items():
    repeated = [v for v in counts.values() if len(v) > 1]
    print(
        shape,
        len(set().union(*counts.values())),
        len(counts),
        len(repeated),
        len(set().union(*repeated)),
    )
    print("357", sorted(set().union(*(v for v in counts.values() if 357 in v))))
