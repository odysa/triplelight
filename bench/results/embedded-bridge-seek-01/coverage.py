"""Inspect pinned WDBench shapes without exporting query text."""

import collections
import itertools
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "vldb" / "wdbench"))
from prepare import cases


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


def classify(ts):
    flags = set()
    for (s, p, x), (other, q, y) in itertools.permutations(ts, 2):
        if var(p) or var(q) or not var(s):
            continue
        if s == other and var(x) and var(y) and len({s, x, y}) == 3:
            flags.add("out_star_subpattern")
            if len(ts) == 2:
                flags.add("out_star_exact")
        if not var(x) or not var(y) or x != other or len({s, x, y}) != 3:
            continue
        flags.add("out_chain_subpattern")
        if len(ts) == 2:
            flags.add("out_chain_exact")
        for a, g, o in ts:
            if a == s and not var(g) and not var(o):
                flags.add("guarded_chain_subpattern")
                if len(ts) == 3:
                    flags.add("guarded_chain_exact")
                if (p, q) in pairs:
                    flags.add("guarded_chain_current_pair")
                    if len(ts) == 3:
                        flags.add("guarded_chain_exact_current_pair")
    return flags


base = b"<http://www.wikidata.org/prop/direct/"
pairs = {
    (base + p + b">", base + q + b">")
    for p, q in [(b"P106", b"P31"), (b"P19", b"P625")]
}
counts = collections.Counter()
ids = collections.defaultdict(list)
for case in cases(Path(sys.argv[1]), "full"):
    counts[case.category] += 1
    if re.search(rb"\bGROUP\s+BY\b|\bCOUNT\s*\(", case.query, re.I):
        raise ValueError("aggregate query")
    if case.category == "multiple_bgps":
        ts = triples(case.query)
        for name in classify(ts):
            ids[name].append(case.key)
print(
    "total",
    sum(counts.values()),
    "multiple_bgps",
    counts["multiple_bgps"],
    "aggregate",
    0,
)
for name in [
    "out_star_exact",
    "out_star_subpattern",
    "out_chain_exact",
    "out_chain_subpattern",
    "guarded_chain_exact",
    "guarded_chain_subpattern",
    "guarded_chain_current_pair",
    "guarded_chain_exact_current_pair",
]:
    print(name, len(ids[name]))
    if len(ids[name]) <= 12:
        print(*sorted(ids[name]))
