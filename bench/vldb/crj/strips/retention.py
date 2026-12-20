"""Exhaustive finite checks of fixed-order prefix retention monotonicity."""
from itertools import product
import json

from ..oracle.exhaustive import families


def update(table, x, y):
    """Final paid prefixes after the least number of unconditional paired rounds."""
    while y < table[x]:
        x, y = x+1, y+1
    return x, y


def verify():
    tables = families()["monotone"]
    steps = {}
    local = 0
    domain = range(4)
    for table in tables:
        step = steps[table] = {(x, y): update(table, x, y) for x, y in product(domain, repeat=2)}
        for x, y in step:
            a, b = step[x, y]
            for u, v in product(range(x, 4), range(y+1)):
                c, d = step[u, v]
                local += 1
                if not (c >= a and d <= b and c - a + b - d == u - x + y - v):
                    raise ArithmeticError("mixed-order contraction violated")

    # The first column is common. At the boundary after it each row
    # independently forgets, preserves exhaustion only, or carries its prefix.
    def carry(x):
        return 0, 3 if x == 3 else 0, x

    policies = tuple(product(range(3), repeat=2))
    covers = tuple((p, q) for p, q in product(policies, repeat=2)
                   if p[0] <= q[0] and p[1] <= q[1] and sum(q) == sum(p)+1)
    matrices = retention = coarsening = strict = 0
    for h, i, j, k in product(steps.values(), repeat=4):
        first, y = h[0, 0]
        second, _ = j[0, y]
        a, b = carry(first), carry(second)
        final = {}
        for u, v in policies:
            x1, y1 = i[a[u], 0]
            x2, y2 = k[b[v], y1]
            final[u, v] = (x1, x2, y2)
        for p, q in covers:
            x1, x2, y = final[p]
            a1, a2, z = final[q]
            if a1 < x1 or a2 < x2 or z > y:
                raise ArithmeticError("higher retention increased paired work")
            strict += z < y
        retention += final[1, 1][2] < final[0, 0][2]
        coarsening += final[2, 2][2] < final[1, 1][2]
        matrices += 1
    return dict(local_transitions=local, matrices=matrices, schedules=matrices*len(policies),
                adjacent_policy_pairs=matrices*len(covers), strict_pairs=strict,
                terminal_beats_restart=retention, carry_beats_terminal=coarsening, violations=0)


if __name__ == "__main__":
    print(json.dumps(verify(), indent=2))
