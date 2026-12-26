"""Check both sides of the finite minimax game from the public graph family."""
from dataclasses import asdict
from fractions import Fraction as F
import json

from .exact import reveal
from .family import Family
from .pool import solve
from .probes import instance, run
from .rotations import Schedule, lottery


def check(f, b):
    solution = solve(f, b)
    strategy = list(lottery(f, solution))
    if any(w <= 0 for w, _ in strategy) or sum(w for w, _ in strategy) != 1:
        raise ArithmeticError("not a probability distribution")

    deterministic = []
    for r in range(f.n - b + 1):
        schedule = Schedule(r, tuple(range(f.n - b, f.n)), tuple(range(r, f.n - b)))
        deterministic.append([schedule, F(0)])

    for fault in (None, *range(f.n)):
        data = instance(f, fault)
        reference = reveal(data.graph, data.rows)
        e = u = 0
        for probability, action in strategy:
            observed = run(f, data, b, action)
            e += probability * observed.events
            u += probability * observed.cells
        score = max(e / reference.events, u / reference.cells)
        if score != solution.randomized:
            raise ArithmeticError("mixture does not equalize all inputs")
        for entry in deterministic:
            observed = run(f, data, b, entry[0])
            entry[1] = max(entry[1], F(observed.events, reference.events), F(observed.cells, reference.cells))
    if min(cost for _, cost in deterministic) != solution.deterministic:
        raise ArithmeticError("deterministic trial differs from the bound")
    return dict(family=asdict(f), free_probes=b, schedules=len(strategy),
                deterministic=solution.deterministic, randomized=solution.randomized,
                prior=solution.prior, survival=solution.q[1:-1])


if __name__ == "__main__":
    for case in ((2, 1, 7, 0), (2, 1, 7, 1), (2, 1, 7, 2),
                 (5, 7, 85, 2), (8, 1, 31, 2)):
        print(json.dumps(check(Family(*case[:3]), case[3]), default=str, sort_keys=True))
