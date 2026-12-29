"""Check rejected witnesses, weak directions and literal local enumeration."""

from copy import deepcopy
from itertools import product

from polynomial import evaluate_polynomial
from pricing import Inadmissible, evaluate, trajectory
from roster29 import FIRST, SECOND, alternate, couplings, price_for
from separate import VERTICES, residuals


def rejects(error, function, *args):
    try:
        function(*args)
    except error:
        return
    raise AssertionError("corrupt input accepted")


def literal():
    """Check all residue tuples on a tiny rational example with a fixed group."""
    masses = [[2, 1, 1, 0], [1, 3], [3, 0, 0, 1], [0, 4]]
    first, last = [1, 1, 3, 1], [3, 1, 0, 0]
    for a, b in VERTICES:
        tables = []
        for mass, x, y in zip(masses, first, last, strict=True):
            w = [
                a * (j & x).bit_count() + b * (j & y).bit_count()
                for j in range(len(mass))
            ]
            tables.append(
                [
                    sum(q * ((cost + r) // 4) for q, cost in zip(mass, w, strict=True))
                    for r in range(4)
                ]
            )
        compact = residuals(masses[:-1], first[:-1], last[:-1], a, b, 4)
        for m in range(10, 14):
            exact = max(
                sum(table[r] for table, r in zip(tables, shifts, strict=True))
                - 4 * ((m + sum(shifts)) // 4)
                for shifts in product(range(4), repeat=len(tables))
            )
            whole, rem = divmod(m - a, 4)
            assert exact == compact[rem] - 4 * whole


def histories():
    """Enumerate 64 relaxed schedules with a dirty word and two clean crossings."""
    from problem import Problem

    p = Problem(2, 3, [(0, 3), (1, 0), (3,)], [1], slots=1)
    assert set(p.after) == {0, 1, 3, 4, 5, 6} and p.taxed == {5, 6}
    z = [1, 2, 3, 1, 0, 0]
    for mixed, marked in product((0, 1), repeat=2):
        cuts = [1, 2] if mixed else [2]
        row = {"prices": [], "rows": [[2, cuts, [3] if marked else []]]}
        expected = []
        for bits in product((0, 1), repeat=6):
            ids = {s for s, bit in zip(p.after, bits, strict=True) if bit}
            bill, load = trajectory(p, ids)
            # Only the common-end group 3,4 can have a nonzero floor.
            lhs = ((1 + mixed) * (3 in ids) + (4 in ids) + marked) // 2
            rhs = (1 + mixed + marked) // 2
            ordinary = sum(q * (n - 1) for q, n in zip(z, load, strict=True))
            expected.append(8 * bill + ordinary + 2 * (lhs - rhs))
        exact = min(expected), 2 if not (mixed or marked) else 0
        assert evaluate(p, z, row, 1) == evaluate_polynomial(p, z, row, 1) == exact


def check(packets, proof):
    literal()
    histories()
    for i, p, z, released, _, _ in packets:
        if i == 21:
            direction = proof["directions"]["21"]
            assert evaluate(p, z, direction, 4)[0] < evaluate(p, z, direction, 0)[0]
        if i != 29:
            continue
        direction = proof["directions"]["29"]
        rejects(Inadmissible, evaluate, p, z, direction, 8)
        rejects(Inadmissible, evaluate, p, z, dict(direction, prices=[]), 8)
        broken = deepcopy(direction)
        broken["rows"][0][2] = [504, 504]
        rejects(AssertionError, evaluate, p, z, broken, 4)
        broken["rows"][0][2] = [len(p.items)]
        rejects(AssertionError, evaluate, p, z, broken, 4)
        broken["rows"][0][2] = [504]
        broken["rows"][0][1] = [56, 56]
        rejects(AssertionError, evaluate, p, z, broken, 4)
        # Reusing the same inequality twice exceeds the product budget.
        double = price_for(FIRST, SECOND)
        double["rows"][1] = double["rows"][0]
        rejects(Inadmissible, evaluate, p, z, double, 4)
        # An exchange must add a missing stay. Deleting the same stay in
        # both editions cannot produce the two different upper witnesses.
        x, y = alternate(released, proof["toggle_29"])
        edits = deepcopy(proof["changes_29"])
        edits["exchange"][1] = edits["exchange"][0]
        rejects(AssertionError, couplings, p, z, x, y, edits)
        edits = deepcopy(proof["changes_29"])
        edits["drop"][1] = edits["drop"][0]
        rejects(AssertionError, couplings, p, z, x, y, edits)
        bad = deepcopy(proof["toggle_29"])
        bad[0].append(len(p.items))
        a, _ = alternate(released, bad)
        rejects(AssertionError, trajectory, p, a)
        return
    raise AssertionError("missing roster 29")
