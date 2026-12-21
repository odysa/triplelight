"""An exact matrix game over positive query cost ratios, with a checkable saddle point."""
from fractions import Fraction

from corpus_pack import require


def verify(rows, ratios, choice, defense, value):
    """A distribution over policies gives an upper bound. A distribution over rows gives a lower bound."""
    for weights, names in ((choice, ratios), (defense, rows)):
        require(weights.keys() <= set(names) and all(x > 0 for x in weights.values())
                and sum(weights.values()) == 1, "invalid game probabilities")
    require(all(sum(p * ratios[a][i] for a, p in choice.items()) <= value
                for i in range(len(rows))), "unsafe policy choice")
    require(all(sum(defense.get(row, 0) * x for row, x in zip(rows, costs, strict=True)) >= value
                for costs in ratios.values()), "invalid game lower bound")


def solve(rows, ratios):
    """Minimize the largest expected normalized cost. Use Bland's rule on the reciprocal packing LP."""
    arms = list(ratios)
    m, n = len(rows), len(arms)
    require(m > 0 and n > 0 and len(set(rows)) == m, "missing game or repeated endpoint")
    require(all(len(costs) == m and all(type(x) in (int, Fraction) and x >= 1 for x in costs)
                for costs in ratios.values()), "invalid endpoint ratios")
    # Maximize sum(z) with ratios @ z <= 1 and z >= 0. Start with all slacks basic.
    basis = list(range(n, n+m))
    tableau = [[Fraction(ratios[a][i]) for a in arms] + [Fraction(int(i == j)) for j in range(m)]
               + [Fraction(1)] for i in range(m)]
    objective = [Fraction(-1)]*n + [Fraction(0)]*(m+1)
    tableau.append(objective)
    while True:
        enter = next((j for j, x in enumerate(objective[:-1]) if x < 0), None)
        if enter is None:
            break
        _, _, leave = min((row[-1]/row[enter], basis[i], i)
                          for i, row in enumerate(tableau[:-1]) if row[enter] > 0)
        pivot = tableau[leave]
        pivot[:] = [x / pivot[enter] for x in pivot]
        for i, row in enumerate(tableau):
            if i != leave and row[enter]:
                row[:] = [x - row[enter]*y for x, y in zip(row, pivot)]
        basis[leave] = enter

    value = 1 / objective[-1]
    choice = {arms[b]: value * tableau[i][-1] for i, b in enumerate(basis) if b < n and tableau[i][-1]}
    defense = {name: value * objective[n+i] for i, name in enumerate(rows) if objective[n+i]}
    # Prefer a deterministic minimizer when one exists. The same dual still certifies it.
    for name, costs in ratios.items():
        if max(costs) == value:
            choice = {name: Fraction(1)}
            break
    verify(rows, ratios, choice, defense, value)
    return dict(weights=choice, ratio=value, certificate=defense)
