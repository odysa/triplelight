#!/usr/bin/env python3
"""Closed fixed prefixes and a returning closure with independently known counts."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from run_queries import canonical
finally:
    # Leave the workloads directory ahead of bench/vldb/products.py.
    sys.path.pop(0)

FAMILIES = ("ring", "loops", "hub", "dense", "bridge", "order", "dag")


def arcs(family, n):
    if family == "ring":
        for x in range(n):
            yield x, (x + 1) % n
    elif family == "loops":
        for x in range(n):
            yield x, x
    elif family == "hub":
        for x in range(1, n):
            yield 0, x
            yield x, 0
    else:
        for x in range(n):
            # Two complete components with every bridge pointing right.
            start = {"dense": 0, "bridge": 0 if x < n // 2 else n // 2,
                     "order": x, "dag": x + 1}[family]
            for y in range(start, n):
                yield x, y


def witnesses(family, n, k):
    if family in ("ring", "loops", "order"):
        return n
    if family == "hub":
        leaves = n - 1
        return 2 * leaves ** ((k + 1) // 2) if k % 2 else n * leaves ** (k // 2)
    if family == "dense":
        return n ** (k + 1)
    if family == "bridge":
        a = n // 2
        return a ** (k + 1) + (n - a) ** (k + 1)
    if family == "dag":
        return 0
    raise ValueError("unknown family")


def query(family, n, k, predicate):
    count = witnesses(family, n, k)
    if count >= 1 << 64:
        raise ValueError("choose sizes and lengths with an exact u64 count")
    # A positive prefix makes the identity suffix legal only on a cycle.
    suffix = "*" if family in ("loops", "order", "dag") else "+"
    path = "/".join([predicate] * (k + 1)) + suffix
    request = f"SELECT (COUNT(*) AS ?count) WHERE {{ ?x {path} ?x }}".encode()
    cell = dict(type="literal", value=str(count), datatype="http://www.w3.org/2001/XMLSchema#integer")
    body = json.dumps(dict(head=dict(vars=["count"]), results=dict(bindings=[dict(count=cell)])))
    result = canonical(body, False)
    return request, dict(id=f"{family}-{n}-{k}", family=family, n=n, links=k, suffix=suffix,
                         expected_count=count, variables=["count"], typed=result, ordered=result,
                         query_sha256=hashlib.sha256(request).hexdigest())


def generate(folder, sizes, links, families=FAMILIES):
    if any(not group or len(set(group)) != len(group) for group in (sizes, links, families)):
        raise ValueError("nonempty lists of distinct values required")
    if min(sizes) < 2 or min(links) < 1 or max(links) > 32 or not set(families) <= set(FAMILIES):
        raise ValueError("sizes >= 2, lengths 1..32 and known families required")
    cases = []
    plans = []
    for n in sizes:
        for family in families:
            predicate = f"<urn:closed:{family}:{n}>"
            tests = [query(family, n, k, predicate) for k in links]
            plans.append((n, family, predicate, tests))
    folder.mkdir()
    queries = folder / "queries"
    queries.mkdir()
    h = hashlib.sha256()
    triples = 0
    with (folder / "graph.nt").open("xb") as out:
        for n, family, predicate, tests in plans:
            for s, t in arcs(family, n):
                line = f"<urn:vertex:{s}> {predicate} <urn:vertex:{t}> .\n".encode()
                h.update(line)
                out.write(line)
                triples += 1
            for text, case in tests:
                (queries / (case["id"] + ".rq")).write_bytes(text)
                cases.append(case)
    meta = dict(format="crj-workloads-v1", split="closed-counts", graph_sha256=h.hexdigest(),
                triples=triples, sizes=list(sizes), links=list(links), cases=cases)
    with (folder / "manifest.json").open("x") as out:
        print(json.dumps(meta, indent=2), file=out)
    return meta


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--sizes", type=int, nargs="+", default=[8, 32, 64])
    parser.add_argument("--links", type=int, nargs="+", default=[2, 6])
    parser.add_argument("--families", choices=FAMILIES, nargs="+", default=list(FAMILIES))
    args = parser.parse_args()
    suite = generate(args.output, args.sizes, args.links, args.families)
    print(len(suite["cases"]), suite["triples"], suite["graph_sha256"])
