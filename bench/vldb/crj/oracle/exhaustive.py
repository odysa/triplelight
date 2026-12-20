"""Reproduce both two-by-two proof checks without a graph or an executor."""

from fractions import Fraction
from itertools import combinations_with_replacement, product
import json

from .cut import Certificate, minimum

PAIRS = ((0, 0), (0, 1), (1, 0), (1, 1))
VECTORS = tuple(product(range(4), repeat=4))


def families():
    free = (0, 0, 0, 0)
    thresholds = [free] + [(b,) * a + (0,) * (4 - a) for a, b in product(range(1, 4), repeat=2)]
    general = [tuple(reversed(row)) + (0,) for row in combinations_with_replacement(range(4), 3)]
    return {"thresholds": thresholds, "monotone": general}


def brute(rows):
    """Use the literal truth tables on all 256 vectors, separately from the cut."""
    a, b, c, d = rows
    return min(x + y + u + v for x, y, u, v in VECTORS
               if a[x] <= u and b[x] <= v and c[y] <= u and d[y] <= v)


def worst(rows):
    a, b, c, d = rows
    visited = {}

    def visit(x, y, u, v):
        key = x, y, u, v
        if key not in visited:
            cost = 0
            if a[x] > u:
                cost = max(cost, 2 + visit(x + 1, y, u + 1, v))
            if b[x] > v:
                cost = max(cost, 2 + visit(x + 1, y, u, v + 1))
            if c[y] > u:
                cost = max(cost, 2 + visit(x, y + 1, u + 1, v))
            if d[y] > v:
                cost = max(cost, 2 + visit(x, y + 1, u, v + 1))
            visited[key] = cost
        return visited[key]

    return visit(0, 0, 0, 0), len(visited)


def check(tables):
    # Slopes of the truth tables encode the minimal true prefixes.
    certs = {row: Certificate(tuple((i, b) for i, b in enumerate(row) if not i or b != row[i - 1]))
             for row in tables}
    states = violations = discrepancies = zero = tight = 0
    maximum = Fraction(0)
    for rows in product(tables, repeat=4):
        opt = brute(rows)
        allocation = minimum({key: certs[row] for key, row in zip(PAIRS, rows)})
        discrepancies += opt != allocation.cost
        work, reached = worst(rows)
        states += reached
        violations += work > 2 * opt
        if opt == 0:
            zero += 1
        else:
            maximum = max(maximum, Fraction(work, opt))
            tight += work == 2 * opt
    return dict(functions=len(tables), instances=len(tables) ** 4, vectors_per_instance=len(VECTORS),
                reachable_states=states, zero_opt=zero, tight_positive=tight, worst_ratio=str(maximum),
                violations=violations, cut_discrepancies=discrepancies)


def run():
    result = {name: check(tables) for name, tables in families().items()}
    for name, states in (("thresholds", 178_058), ("monotone", 3_530_026)):
        row = result[name]
        if (row["reachable_states"] != states or row["violations"] or row["cut_discrepancies"]
                or row["zero_opt"] != 1 or row["worst_ratio"] != "2"):
            raise ArithmeticError(f"unexpected {name} result: {row}")
    return result


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
