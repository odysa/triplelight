"""Check every withheld answer arithmetically recovered from tiny graph bags."""
import argparse
from collections import Counter
from hashlib import sha256
import json

from . import factor_counts, factor_forms, grammar, tiny
from .mutations import P, Q, X, Y, Z, L, A, B
from ..cardinality.capture import canonical
from audit_pack import require


def queries():
    yield from tiny.examples()
    for p, q in ((P, Q), (Q, P), (P, P), (Q, Q), (("|", P, Q), P), (("|", P, P), Q),
                 (("*", Q), P), (("+", Q), Q)):
        yield tiny.Pattern(((X, p, Y), (Z, q, L)))
        yield tiny.Pattern(((A, p, X), (B, q, Z)))
    for p, q in ((P, Q), (Q, P)):
        yield tiny.Pattern(((X, p, Y), (X, ("+", p), Y)))
        yield tiny.Pattern(((X, p, Y), (Y, p, L), (X, ("+", p), L)))
        yield tiny.Pattern(((X, ("*", p), X), (Z, q, L)))
        yield tiny.Pattern(((X, ("*", p), X),))
        yield tiny.Pattern(((X, ("?", p), X),))
        yield tiny.Pattern(((X, p, Y), (Z, ("|", q, q), L)))
        yield tiny.Pattern(((X, p, Y), (Y, q, X), (X, ("*", ("|", p, q)), Y)))


def sweep(limit=None):
    examples = list(queries())
    inputs = {item.case(i).key: grammar.read(item.case(i)) for i, item in enumerate(examples)}
    plain = factor_forms.compile_all(inputs, simplify=False)[0]
    reduced = factor_forms.compile_all(inputs)[0]
    require(plain.keys() == reduced.keys(), "unexpected coverage change")
    methods = (("products", plain, False), ("linear", plain, True), ("semantic", reduced, True))
    stats = {name: Counter() for name, _, _ in methods}
    records = sha256()
    warnings = []
    for i, graph in enumerate(tiny.graphs()):
        if limit is not None and i >= limit:
            break
        sizes = {k: len(row.bag(graph)) for k, row in zip(inputs, examples, strict=True)}
        for fold in range(4):
            observed = {k: sizes[k] for j, k in enumerate(inputs) if j % 4 != fold and k in plain}
            for name, forms, sums in methods:
                estimates = factor_counts.Equations(forms, observed).infer(sums=sums)[0]
                for k in sorted(plain.keys() - observed.keys()):
                    expected, result = sizes[k], estimates.get(k)
                    stats[name]["attempts"] += 1
                    records.update(canonical([i, fold, name, k, expected, result]))
                    if result is None:
                        continue
                    stats[name]["proved"] += 1
                    stats[name]["positive"] += bool(result)
                    if result != expected:
                        warnings.append([i, fold, name, k, expected, result])
    return dict(format="wd-equation-graphs-v1", queries=len(inputs), supported=len(plain),
                records_sha256=records.hexdigest(), summary=stats, contradictions=warnings)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--limit", type=int)
    args = cli.parse_args()
    receipt = sweep(args.limit)
    print(json.dumps(receipt, sort_keys=True, indent=2))
    raise SystemExit(int(bool(receipt["contradictions"])))
