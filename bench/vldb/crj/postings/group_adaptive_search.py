"""Optional floating-point basis discovery for the four-rank adaptive game.

Every candidate is independently checked by group_adaptive.verify.
The verification path does not import this search code.
"""
import argparse
from functools import cache
import json

from . import group_adaptive as game


def pricing(h):
    """Compile histories once, indexed by possible allocations and available ranks."""
    @cache
    def prepare(ids, candidates, rest):
        if len(candidates) == game.RANKS-game.PROBES:
            return lambda _weights: (0, "")
        children = []
        for j in candidates:
            by_mass = [[] for _ in range(rest+1)]
            for i in ids:
                by_mass[game.SPLITS[i][j]].append(i)
            finish = by_mass.pop()
            branches = [prepare(tuple(a), candidates-{j}, rest-v) for v, a in enumerate(by_mass)]
            children.append((str(j+1), finish, branches))

        def decide(weights):
            cost = sum(weights[i] for i in ids)
            gain, plan = 0, "0"
            for digit, finish, branches in children:
                total = h*sum(weights[i] for i in finish)-cost
                codes = []
                for visit in branches:
                    value, code = visit(weights)
                    total += value
                    codes.append(code)
                if total > gain:
                    gain, plan = total, digit+"".join(codes)
            return gain, plan

        return decide

    result = prepare(tuple(range(len(game.SPLITS))), frozenset(range(game.RANKS)), game.EXCESS)
    prepare.cache_clear()
    return result


def discover(charged, limit):
    """Start with immediate stopping, then price a complete adaptive decision tree."""
    game_h = game.panel(4, charged).cap-game.PROBES-int(charged)
    price = pricing(game_h)
    base = [game.PROBES+rank for rank in game.LAST]
    n = len(base)
    # Integer basis identifiers mark the surplus for a split.
    # Each string gives a complete deterministic policy.
    basis = ["0", *range(1, n)]
    inverse = [[float(-int(i == j)) for j in range(n)] for i in range(n)]
    for i in range(n):
        inverse[i][0] = base[i]/base[0]
    inverse[0][0] = 1/base[0]
    for _ in range(limit):
        masses = list(map(sum, inverse))
        active = [row for code, row in zip(basis, inverse, strict=True) if isinstance(code, str)]
        weights = list(map(sum, zip(*active, strict=True)))
        index = min(range(n), key=weights.__getitem__)
        if weights[index] < -1e-9:
            entering = index
            direction = [-row[index] for row in inverse]
        else:
            _, entering = price(weights)
            tree = game.decode(entering)
            column = [x+game.play(tree, split, game_h)
                      for x, split in zip(base, game.SPLITS, strict=True)]
            if sum(w*g for w, g in zip(weights, column, strict=True)) <= 1+1e-9:
                proposal = dict(rows=[i for i in range(n) if i not in basis],
                                trees=[code for code in basis if isinstance(code, str)])
                game.verify(charged, proposal)
                return proposal
            direction = [sum(x*y for x, y in zip(row, column, strict=True)) for row in inverse]
        pivot = min((max(0, x)/v, -v, i)
                    for i, (x, v) in enumerate(zip(masses, direction, strict=True)) if v > 1e-9)[2]
        basis[pivot] = entering
        row = [x/direction[pivot] for x in inverse[pivot]]
        for i, v in enumerate(direction):
            if i != pivot and v:
                inverse[i] = [x-v*a for x, a in zip(inverse[i], row, strict=True)]
        inverse[pivot] = row
    raise ValueError("pivot budget exhausted before an exact certificate was found")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=100000)
    args = parser.parse_args()
    print(json.dumps({name: discover(flag, args.limit) for name, flag in (("charged", True), ("free", False))},
                     indent=2, sort_keys=True))
