"""Audit possible exposure to a binding supplied outside an OPTIONAL right operand."""
import argparse
from collections import Counter
from itertools import product
import json
from pathlib import Path

from . import bounds, tiny
from .grammar import Clause, exposed, variable
from .mutations import A, P, Q, X, Y
from ..cardinality.capture import canonical
from audit_pack import require
from prepare import digest


def self_join(group):
    """Recognize a repeated copy of an optional extension of a unary anchor."""
    if len(group.required) != 1 or len(group.optional) != 2:
        return False
    child, repeated = group.optional
    if repeated != Clause(group.required, (child,)) or child.optional or len(child.required) != 1:
        return False
    lhs, rhs = group.required[0].edge, child.required[0].edge
    if not lhs or not rhs:
        return False
    key, p, term = lhs
    shared, q, extra = rhs
    return (shared == key != extra and variable(key) and variable(extra)
            and all(not variable(v) for v in (p, q, term)))


def finite():
    # Every partial mapping on two variables with two possible terms per name.
    values = (None, "a", "b")
    mappings = [dict((k, v) for k, v in zip("xy", pair, strict=True) if v is not None)
                for pair in product(values, repeat=2)]

    def compatible(i, j):
        a, b = mappings[i], mappings[j]
        return all(a[k] == b[k] for k in a.keys() & b.keys())

    checks = Counter()
    for weights in product(range(3), repeat=len(mappings)):
        indexes = [i for i, count in enumerate(weights) for _ in range(count)]
        size = sum(compatible(i, j) for i in indexes for j in indexes)
        support = [i for i, value in enumerate(weights) if value]
        criterion = max(weights) <= 1 and not any(compatible(i, j) for i in support for j in support if i != j)
        require(size >= len(indexes) and (size == len(indexes)) == criterion, "wrong idempotence test")
        checks["bags"] += 1
        checks["equal"] += criterion

    # A repeated optional extension with the same mandatory anchor.
    base = ((X, P, A),)
    simple = tiny.Pattern(base, (tiny.Pattern(((X, Q, Y),)),))
    repeated = tiny.Pattern(base, (*simple.arms, simple))
    for graph in tiny.graphs():
        before, after = simple.bag(graph), repeated.bag(graph)
        require(sorted(map(canonical, before)) == sorted(map(canonical, after)), "self join changed the bag")
        checks["graphs"] += 1
        checks["rows"] += len(before)
    return checks


def evaluate(root):
    questions, syntax = bounds.corpus(root)
    exact, _, _, _ = bounds.inputs()
    review = Counter()
    possible = []
    for key, branches in questions.items():
        if not key.startswith("opts/"):
            continue
        [group] = branches
        arms = list(exposed(group))
        require(arms, "unexpected empty family member")
        review["originals"] += 1
        review["right_operands"] += len(arms)
        review["possible_exposures"] += sum(arms)
        if any(arms):
            possible.append(key)
            if self_join(group):
                review["self_idempotent"] += 1
                if key in exact:
                    review["prior_exact"] += 1
                    review["prior_rows"] += exact[key][1]
    return dict(format="optional-boundary-v1", syntax_sha256=syntax, summary=review,
                possible_sha256=digest(canonical(sorted(possible))), finite=finite())


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("source", type=Path)
    print(json.dumps(evaluate(cli.parse_args().source), indent=2, sort_keys=True))
