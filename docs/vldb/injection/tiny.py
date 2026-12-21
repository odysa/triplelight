"""Enumerate all binary edge masks and compare every transferred bag bound with explicit joins."""
import argparse
from collections import Counter
from dataclasses import dataclass
from hashlib import sha256
from itertools import product
import json

from . import grammar, optional, separator, transfer
from .mutations import A, B, C, D, P, Q, U, X, Y, Z, L, select
from ..cardinality.capture import canonical
from ..cardinality.volume_cases import explicit, term
from prepare import Case


@dataclass(frozen=True)
class Pattern:
    atoms: tuple
    arms: tuple = ()

    def text(self):
        terms = " . ".join(f"{s} {term(p)} {o}" for s, p, o in self.atoms)
        return terms + "".join(" OPTIONAL { " + arm.text() + " }" for arm in self.arms)

    def case(self, rank):
        path = any(isinstance(a[1], tuple) for a in self.atoms)
        family = "paths" if path else "opts" if self.arms else "multiple_bgps"
        return Case(family, rank, select(self.text()).encode())

    def bag(self, graph):
        rows = explicit(graph, self.atoms)
        for child in self.arms:
            other = child.bag(graph)
            next_rows = []
            for left in rows:
                joined = [left | right for right in other
                          if all(left[k] == right[k] for k in left.keys() & right.keys())]
                next_rows.extend(joined or [left])
            rows = next_rows
        return rows


def examples():
    for atom in ((X, P, Y), (X, P, X), (X, P, A), (A, P, X), (X, P, B), (B, P, X),
                 (X, Q, Y), (X, Q, A), (A, Q, X), (X, Q, B), (B, Q, X),
                 (X, L, Y), (X, L, X), (P, Q, X), (X, P, P)):
        yield Pattern((atom,))
    for path in (("*", P), ("+", P), ("?", P), ("^", ("*", P)), ("*", ("|", P, Q)),
                 ("+", ("|", ("^", P), Q)), ("|", P, P), ("|", P, Q), ("/", P, Q),
                 ("/", ("*", P), ("*", Q)), ("*", ("/", P, Q))):
        yield Pattern(((X, path, Y),))
        yield Pattern(((A, path, X),))
    for chain in (
        ((X, P, Y), (X, Q, Z)), ((X, P, Y), (Z, Q, A)), ((X, P, Y), (Y, Q, Z)),
        ((X, P, Y), (Y, Q, Z), (Z, P, X)), ((X, P, Y), (X, P, Y)),
        ((X, P, Y), (Y, ("*", P), Z)), ((X, ("*", P), U), (X, ("*", Q), X)),
        ((X, L, Y), (L, ("*", Q), L)), ((X, P, Y), (Z, Q, L)), ((X, ("*", Q), Y), (Z, ("*", P), L)),
    ):
        yield Pattern(chain)
    outer = ((A, P, X),)
    left, right = Pattern(((A, Q, Y),)), Pattern(((B, Q, Y),))
    yield Pattern(outer, (left,))
    yield Pattern(outer, (left, right))
    yield Pattern(outer, (right, left))
    yield Pattern(outer, (Pattern(((X, Q, Y),)), right))
    yield Pattern(outer, (Pattern(((X, Q, Y),)), Pattern(((B, Q, Z),))))
    yield Pattern(outer, (Pattern(left.atoms, (Pattern(((B, P, X),)),)),))
    yield Pattern(outer, (Pattern(((A, P, Z),)), Pattern(left.atoms, (Pattern(((B, Q, Z),)),))))
    yield Pattern(outer, (Pattern(left.atoms, (Pattern(((Y, P, Z),)),)), Pattern(((Z, Q, X),))))


def graphs():
    universe = list(product((A, B), (P, Q), (A, B)))
    for mask in range(1 << len(universe)):
        yield [triple for bit, triple in enumerate(universe) if mask & (1 << bit)]
    yield [(A, P, B), (P, Q, A), (A, Q, P)]
    yield [(A, P, '"01"'), (A, P, '"1"'), (A, Q, "_:g"), ("_:g", Q, A)]
    yield [(A, P, C), (A, Q, B), (B, Q, D), (A, P, D)]
    yield [(P, P, P), (Q, Q, Q), (P, Q, Q)]


def check(limit=None):
    patterns = list(examples())
    cases = [item.case(i) for i, item in enumerate(patterns)]
    queries = {q.key: grammar.read(q) for q in cases}
    counts = Counter()
    trials = Counter()
    errors = []
    stream = sha256()
    for i, db in enumerate(graphs()):
        if limit is not None and i >= limit:
            break
        counts["graphs"] += 1
        sizes = {q.key: len(p.bag(db)) for p, q in zip(patterns, cases, strict=True)}
        graph = dict(expected_subjects=len({s for s, _, _ in db}), expected_triples=len(db))
        index = transfer.Index(queries, sizes, graph)
        for key, branches in queries.items():
            bounds = index.derive(key, branches)
            lifted, _, _ = optional.lifts(index, key, branches[0])
            separate = transfer.plus([separator.solve(index, g, key) for g in branches], "alternative")
            claims = {k: proof.lower for k, proof in bounds.items()}
            claims.update(lifted=lifted.lower, separator=separate.lower)
            stream.update(canonical([i, key, sizes[key], claims]))
            counts["targets"] += 1
            for label, value in claims.items():
                if value > sizes[key]:
                    errors.append([i, key, label, sizes[key], value])
                if value:
                    trials[label] += 1
                counts["tests"] += 1
    return dict(patterns=len(patterns), totals=counts, nonzero=trials, conflicts=errors,
                records_sha256=stream.hexdigest())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int)
    params = parser.parse_args()
    result = check(params.limit)
    print(json.dumps(result, indent=2, sort_keys=True))
    raise SystemExit(int(bool(result["conflicts"])))
