#!/usr/bin/env python3
"""Check zero diagonals and bounded chain sizes directly from the pinned WDBench base.

Read the unified dictionary and checked V5 frames in Python. This verifier uses no
TripleLight query worker. It proves empty bags and gives exact cardinalities of
two-edge chains, without claiming a typed result for any oversized answer.
"""

import argparse
from bisect import bisect_left
from collections import Counter
from contextlib import ExitStack
import json
from pathlib import Path
import sys

import audit
import audit_pack
from audit_pack import STORE, SUPPORT, encoded, parse, require
from packed_compare import checked_outcomes, unpack, validate
from packed_components import components
from packed_dispatch import triples
from packed_terms import lookup, typed
from prepare import cases, digest, manifest
from run import TRIPLES

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from verify_frames import Index


def rows(index, *prefix):
    n = len(prefix)
    first = bisect_left(range(index.blocks), prefix, key=lambda i: index.entry(i)[:n])
    for i in range(first, index.blocks):
        for row in index.read(i):
            if row[:n] > prefix:
                return
            if row[:n] == prefix:
                yield row[n:]


def classify(atoms):
    for s, p, o in atoms:
        if s.startswith(b"?") and s == o and p.startswith(b"<"):
            return "diagonal", (p,)
    if len(components(atoms)) != 1:
        return None
    unary = [(s, p, o) for s, p, o in atoms if o.startswith(b"<")]
    require(len(unary) == 2 and unary[0][0] == unary[1][0], "unhandled connected case")
    root = unary[0][0]
    edges = [t for t in atoms if t not in unary]
    if len(edges) == 1:
        s, p, o = edges[0]
        require(s == root and o.startswith(b"?") and o != root, "unexpected star")
        return "star", (p, *unary[0][1:], *unary[1][1:])
    require(len(edges) == 2, "unexpected connected BGP")
    links = [(p, q) for s, p, middle in edges for node, q, end in edges
             if s == root and node == middle and len({root, middle, end}) == 3
             and all(t.startswith(b"?") for t in (root, middle, end))]
    require(len(links) == 1, "expected a directed chain")
    return "chain", (*links[0], *unary[0][1:], *unary[1][1:])


def chain(pso, pos, first, second, p, o, q, r):
    # Only original SELECT * multiplicities matter here. Distinct subjects
    # passing both constraints contribute the full visible extension degree.
    allowed = {x for (x,) in rows(pos, p, o)}
    n, m = len(allowed), 0
    common = set()
    for (x,) in rows(pos, q, r):
        m += 1
        if x in allowed:
            common.add(x)
    degrees = Counter(b for b, _ in rows(pso, second))
    unrestricted = witnesses = result = 0
    for a, b in rows(pso, first):
        degree = degrees[b]
        unrestricted += degree
        if a in common:
            witnesses += 1
            result += degree
    return dict(shape="chain", unary_rows=[n, m], intersection=len(common), restricted_first=witnesses,
                unrestricted_rows=unrestricted, rows=result)


def diagonal(pso, pos, predicate, names):
    stats = {}
    for name, index in (("pso", pso), ("pos", pos)):
        total = hits = 0
        for u, v in rows(index, predicate):
            total += 1
            hits += u == v
        stats[name] = dict(total=total, equal=hits)
    require(stats["pso"] == stats["pos"] and stats["pso"]["equal"] == 0, "no empty diagonal proof")
    return dict(shape="diagonal", orders=stats, rows=0, typed=[0, digest(json.dumps(sorted(names)).encode())])


def star(pso, pos, dictionary, head, edge, p, o, q, r):
    # Traverse the two sorted subject columns once. Only intersection
    # survivors and the bounded final solution bag remain in memory.
    left, right = rows(pos, p, o), rows(pos, q, r)
    x, y = next(left, None), next(right, None)
    common = set()
    while x and y:
        if x == y:
            common.add(x[0])
        if x < y:
            x = next(left, None)
        else:
            y = next(right, None)
    bag = []
    for a, b in rows(pso, edge):
        if a in common:
            require(len(bag) < audit_pack.LIMITS["max_rows"], "unexpected oversized star")
            bag.append((a, b))
    kinds = Counter(str(x >> 60) for pair in bag for x in pair)
    result = dict(shape="star", intersection=len(common), rows=len(bag), kinds=kinds)
    if set(kinds) <= {"1", "2", "3"}:
        terms = {x for pair in bag for x in pair}
        labels, _ = lookup(dictionary, terms, reverse=True)
        result.update(typed=typed(head, bag, labels))
    else:
        result["unsupported"] = "inline or unknown datatype"
    return result


def select(source, public, extra=()):
    validate(public)
    population = cases(source, "full")
    require(digest(encoded(manifest(population, "full"))) == SUPPORT["full_manifest_sha256"], "unknown corpus")
    records = unpack(public["attempts"]["ids.off"], public["shapes"], False)
    baseline = checked_outcomes(records, public["shapes"])
    selected = {}
    for case in population:
        outcome = baseline.get(case.key)
        if case.category != "multiple_bgps" or not (outcome == "memory_limit"
                                                      or (case.key in extra and isinstance(outcome, list))):
            continue
        atoms = triples(case)
        if plan := classify(atoms):
            if plan[0] == "star":
                s, _, o = next(atom for atom in atoms if atom[2].startswith(b"?"))
                names = (s[1:].decode("ascii"), o[1:].decode("ascii"))
                require(set(names) == case.variables, "unexpected projected variables")
            else:
                names = case.variables
            selected[case.key] = (*plan, names)
    return selected


def run(args):
    receipt = args.dispatch.read_bytes()
    public = parse(receipt)
    extra = set()
    evidence = {}
    if args.reference:
        reference = args.reference.read_bytes()
        pack = parse(reference)
        audit_pack.validate(pack)
        require(pack["suite"] == "full" and list(pack["modes"]) == ["jena"], "need full Jena pack")
        jena = pack["modes"]["jena"]["outcomes"]
        scope = args.scope.read_bytes()
        groups = audit.groups(list(public["shapes"]), audit.dimensions(parse(scope)))
        extra = {k for k in public["shapes"] if not isinstance(jena[k], list)
                 or k not in groups["mapping_insensitive"]}
        evidence.update(reference_sha256=digest(reference), scope_sha256=digest(scope))
    selected = select(args.source, public, extra)
    require(digest((args.store / "MANIFEST").read_bytes()) == STORE, "wrong store")
    words = {x for _, terms, _ in selected.values() for x in terms}
    ids, identity = lookup(args.store / "dictionary.unified", words)
    results = {}
    report = dict(protocol="checked-bgp-prefix-v1", base_sha256=STORE, dispatch_sha256=digest(receipt),
                  directory_sha256={"dictionary": identity}, cases=results, **evidence)
    args.output.touch(exist_ok=False)
    with ExitStack() as stack:
        pso, pos = (Index(args.store / name, stack) for name in ("pso", "pos"))
        for index in (pso, pos):
            require(index.count == TRIPLES and index.magic == b"RDFIDX05", "expected pinned V5 orders")
            report["directory_sha256"][index.path.name] = index.identity
        for key, (shape, terms, names) in selected.items():
            keys = [ids[x] for x in terms]
            if shape == "chain":
                result = chain(pso, pos, *keys)
            elif shape == "star":
                result = star(pso, pos, args.store / "dictionary.unified", names, *keys)
            else:
                result = diagonal(pso, pos, *keys, names)
            results[key] = result
            args.output.write_bytes(encoded(report))
            print(key, result, flush=True)
    checks = {}
    for arm, entries in public["attempts"].items():
        records = unpack(entries, public["shapes"], arm.startswith("http."))
        checked_outcomes(records, public["shapes"])
        checks[arm] = {}
        for record in records:
            if (proof := results.get(record["case"])) is None:
                continue
            match = record["status"]
            if match == "ok" and "typed" in proof:
                match = "match" if record["typed"] == proof["typed"] else "mismatch"
            elif match == "ok":
                match = "size_only" if record["typed"][0] == proof["rows"] else "mismatch"
            elif "id_rows" in record:
                match = "size_only" if record["id_rows"] == proof["rows"] else "mismatch"
            checks[arm][record["case"]] = match
    report["checks"] = checks
    args.output.write_bytes(encoded(report))
    require(all("mismatch" not in arm.values() for arm in checks.values()), "disagreement with physical evidence")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("store", type=Path)
    parser.add_argument("dispatch", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--reference", type=Path, help="also check unpaired or mapping-unknown typed BGP cases")
    parser.add_argument("--scope", type=Path,
                        default=Path(__file__).resolve().parents[2] / "results/vldb-wave68/scope.json")
    run(parser.parse_args())
