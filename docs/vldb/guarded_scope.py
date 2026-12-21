"""Classify independent mandatory stars whose components each have one injective posting witness."""

import argparse
from collections import Counter
from dataclasses import dataclass
from math import prod
from pathlib import Path

from . import terminal_products as singles
from factor_diagnostic import encoded, write
from factor_scope import MANIFEST, digest, mirror, parse, pinned, require, variables

LIMIT = 16


@dataclass(frozen=True)
class Shape:
    atoms: int
    components: int
    largest: int
    binary: int
    incoming: int


@dataclass(frozen=True)
class Request:
    key: str
    query: bytes
    shape: Shape
    tier: str
    lower: int
    exact: bool


def partition(atoms):
    """Use connected components of the variable incidence graph."""
    left = list(atoms)
    while left:
        group = [left.pop(0)]
        nodes = set(variables(group[0]))
        while True:
            found = next((i for i, atom in enumerate(left) if nodes.intersection(variables(atom))), None)
            if found is None:
                break
            group.append(left.pop(found))
            nodes.update(variables(group[-1]))
        yield group


def classify(query):
    atoms, arms = parse(query)
    if arms or not 3 <= len(atoms) <= LIMIT:
        return None
    for s, p, o in atoms:
        if p.startswith(b"?") or s == o or not (s.startswith(b"?") or o.startswith(b"?")):
            return None
    parts = list(partition(atoms))
    if len(parts) in (1, len(atoms)):
        return None
    incoming = binary = 0
    for group in parts:
        domains = [set(variables(atom)) for atom in group]
        shared = set.intersection(*domains)
        edges = [a for a in domains if len(a) == 2]
        if not shared or len(edges) > 1:
            return None
        if edges:
            binary += 1
            if len(group) > 1:
                root, = shared
                incoming += int(any(o == root and s.startswith(b"?") for s, _, o in group))
    return Shape(len(atoms), len(parts), max(map(len, parts)), binary, incoming)


def requests(checkout):
    evidence = singles.proof()
    cases = [case for case in pinned(checkout) if case.category == "multiple_bgps"]
    require(len(cases) == 681)
    for case in cases:
        if (shape := classify(case.query)) is None:
            continue
        require(singles.disjoint(case.query) is None)
        earlier = case.key in evidence["proofs"]
        require(earlier != (case.key in evidence["controls"]))
        record = evidence["proofs"][case.key]["bounded"] if earlier else evidence["controls"][case.key]
        factors = record["factors"]
        require(type(record["exact"]) is bool and len(factors) == shape.components)
        require(all(type(n) is int and 0 <= n <= singles.corpus_memory.TRIPLES for n in factors))
        yield Request(case.key, mirror(case.query), shape, "joint_refusal" if earlier else "control",
                      prod(factors), record["exact"])


def scope(items):
    require(len(items) == len({p.query for p in items}) == 106)
    shape = Counter(p.shape for p in items)
    proof = [(digest(p.query), p.tier, vars(p.shape), p.lower, p.exact) for p in items]
    return dict(manifest=MANIFEST, proofs=singles.PROOFS, memory=singles.archived.MEMORY, cases=681, assigned=len(items),
                shapes=[dict(vars(group), assigned=n) for group, n in shape.items()],
                tiers=Counter(p.tier for p in items), components=Counter(str(p.shape.components) for p in items),
                cap=singles.corpus_memory.CAP, over=sum(p.lower > singles.corpus_memory.CAP for p in items),
                exact=sum(p.exact for p in items), wide=sum(p.lower.bit_length() > 64 for p in items),
                lower_bits=sorted(Counter(p.lower.bit_length() for p in items).items()),
                assignment=digest(encoded(proof)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("checkout", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    write(args.output, scope(list(requests(args.checkout))))
