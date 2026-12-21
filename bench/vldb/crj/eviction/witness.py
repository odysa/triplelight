"""Tight streams with disjoint empty neighborhoods and no repeated pair."""
from .schedule import limits


def rotating(capacity, offline, policy, phases):
    """Every completed phase has maximal cost. Carry exactly offline forward roots."""
    rank, _ = limits(capacity, policy)
    if not 1 <= offline <= rank or phases < 1:
        raise ValueError("invalid comparison or number of phases")
    p = 0 if policy == "cut" else capacity // 2
    retained = []
    new = 0
    for epoch in range(phases):
        left = retained + list(range(new, new + rank + 1 - len(retained)))
        new = left[-1] + 1
        retained = [left[-1], *left[:offline - 1]]
        base = epoch * rank
        if policy == "flush":
            for i in range(rank):
                yield left[i], base + i
            continue
        swing = policy in ("alternate", "near")
        transpose = swing and (rank - p - 1) % 2

        def edge(i, j):
            if transpose:
                return base + i, left[j]
            return left[i], base + j

        for i in range(p + 1):
            yield edge(i, i)
        for r in range(p + 1, rank + 1):
            if r > p + 1:
                yield edge(r - 1, r - 1)
            for j in range(r):
                if swing and (r - p - 1) % 2:
                    yield edge(j, r)
                else:
                    yield edge(r, j)
