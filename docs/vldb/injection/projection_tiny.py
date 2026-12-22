"""Replay complete tiny graphs, with a separate optimum check by brute force in the tests."""
import argparse
from collections import Counter
from hashlib import sha256
import json

from . import grammar, tiny, transfer, upper
from ..cardinality.capture import canonical


def sweep(limit=None):
    examples = list(tiny.examples())
    cases = [p.case(i) for i, p in enumerate(examples)]
    inputs = {case.key: grammar.read(case) for case in cases}
    records = sha256()
    totals = Counter()
    failures = []
    for i, graph in enumerate(tiny.graphs()):
        if limit is not None and i >= limit:
            break
        totals["graphs"] += 1
        size = {q.key: len(pattern.bag(graph)) for q, pattern in zip(cases, examples, strict=True)}
        metadata = dict(expected_subjects=len({s for s, _, _ in graph}), expected_triples=len(graph))
        source = upper.Index(inputs, size)
        lower = transfer.Index(inputs, size, metadata)
        for key, branches in inputs.items():
            n = size[key]
            totals["attempts"] += 1
            proof = source.solve(key, branches)
            if proof is None:
                totals["uncovered"] += 1
                records.update(canonical([i, key, n, None]))
                continue
            lo = lower.derive(key, branches)["combined"].lower
            (u, v), _ = proof
            records.update(canonical([i, key, n, lo, u, v]))
            if not lo <= n <= v <= u:
                failures.append([i, key, n, lo, u, v])
            totals["covered"] += 1
            totals["tighter"] += v < u
            totals["exact"] += v == lo
            totals["only_half_integral_exact"] += v == lo < u
    return dict(format="wd-projection-fixtures-v1", patterns=len(inputs), totals=totals,
                records_sha256=records.hexdigest(), contradictions=failures)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int)
    args = parser.parse_args()
    result = sweep(args.limit)
    print(json.dumps(result, sort_keys=True, indent=2))
    raise SystemExit(int(bool(result["contradictions"])))
