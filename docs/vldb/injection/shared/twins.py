"""Two unexposed factors encode a hidden decision in a catalog of simple pair requests."""
from dataclasses import dataclass

from ..factor_span import require


@dataclass(frozen=True)
class Twins:
    pairs: dict
    clauses: tuple
    literals: dict
    incidence: tuple


def construct(clauses):
    require(clauses and all(len(c) == 3 and all(type(x) is int and x for x in c) for c in clauses),
            "nonempty 3-CNF required")
    names = sorted({abs(x) for c in clauses for x in c})
    complete = [*clauses, *((x, -x, x) for x in names)]
    edges = set()

    def connect(first, second):
        for u in first:
            for v in second:
                require(u != v, "self loop")
                edges.add(tuple(sorted((u, v))))

    def pair(i, center):
        side = 2 + 2*i, 3 + 2*i
        connect([center], side)
        edges.add(side)
        return side

    left = tuple(pair(i, 0) for i in range(len(complete)))
    right = {}
    for name in names:
        for v in (name, -name):
            right[v] = pair(len(left) + len(right), 1)
        connect(right[name], right[-name])
    for y, clause in zip(left, complete, strict=True):
        for signed in set(clause):
            connect(y, right[signed])
    return Twins(dict(enumerate(sorted(edges))), left, right, tuple(complete))


def values(rows, positive):
    return {i: int(positive.issuperset(s)) for i, s in rows.items()}


def zero_history(rows):
    return {i: 0 for i, s in rows.items() if min(s) >= 2}
