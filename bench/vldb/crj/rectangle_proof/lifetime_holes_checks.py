"""Independent order, reachability and terminal-budget checks for partial matchings."""
from collections import Counter
from itertools import combinations, permutations, product
import json
from random import Random

from .lifetime_chains import Object, partners
from .lifetime_chains_checks import _ancestors, _literal, _need, _paths
from .lifetime_holes import Holes
from .lifetime_holes_cases import cases
from .lifetime_shared import Allocation


def _masks(m, n):
    for k in range(min(m, n)+1):
        for left in combinations(range(m), k):
            for right in permutations(range(n), k):
                yield tuple(zip(left, right, strict=True))


def _check_graph(m, n, mask, stats):
    d = Holes(m, n, mask)
    cells = [(i, j) for i in range(m) for j in range(n) if (i, j) not in mask]
    incoming, ends = partners(cells)
    at = {v: k for k, v in enumerate(cells)}
    reach = _ancestors(incoming)
    _need(len(d.parts) <= 4, "more than two exceptions")
    _need(sorted(at[v] for chain in d.parts for v in chain) == sorted(set(ends.values())),
          "terminal partition")
    stats["shapes"] += 1
    stats["extra_"+str(len(d.parts)-2)] += 1
    for i, cell in enumerate(cells):
        for j, target in enumerate(cells):
            _need(d.reaches(cell, target) == (i in reach[j]), "wrong predecessor")
            if i not in reach[j] and cell[0] < target[0] and cell[1] < target[1]:
                stats["flips"] += 1
        first = [next((j for j, v in enumerate(chain) if i in reach[at[v]]), len(chain))
                 for chain in d.parts]
        flags = sum(1 << k for k, rank in enumerate(first[2:]) if rank == 0)
        _need(d.ranks(cell) == (*first[:2], flags), "first covering terminal")
    stats["comparisons"] += len(cells)**2
    return d, cells, incoming, ends, reach


def _physical(d, cells, incoming, ends, reach, stats, random):
    orders = set(_paths(incoming))
    index = {cell: e for e, cell in enumerate(cells)}
    roles = tuple(ends)
    for _ in range(12):
        costs, truth = [], []
        for _ in range(random.randint(1, 10)):
            picks = random.sample(roles, random.randint(1, min(len(roles), 4)))
            owners = tuple(sorted({ends[o] for o in picks}))
            allowed = set().union(*(reach[v] for v in owners))
            starts = tuple(random.sample(sorted(allowed), random.randint(1, min(4, len(allowed)))))
            fee = random.randint(1, 8)
            keep = random.randint(0, fee)
            costs.append(Allocation(fee, keep, tuple(cells[e] for e in starts),
                                    tuple(i for a, i in picks if a == 0),
                                    tuple(i for a, i in picks if a == 1)))
            truth.append(Object(fee, keep, starts, owners))
        optimal = min(_literal(order, truth) for order in orders)
        oracle = d.prices(costs)
        _need(optimal == oracle.exact(), "wrong optimum")
        for limit in range(sum(t.size for t in costs)+1):
            word = oracle.word(limit)
            stats["budgets"] += 1
            if limit < optimal:
                _need(word is None, "false positive")
                continue
            _need(word is not None, "missing witness")
            order = tuple(index[cell] for cell in d.expand(word))
            _need(order in orders and _literal(order, truth) <= limit,
                  "illegal or expensive expansion")
            stats["expanded"] += 1
        stats["profiles"] += 1
        stats["orders"] += len(orders)


def _small():
    stats, random = Counter(), Random(10713)
    for m, n in product(range(2, 6), repeat=2):
        for mask in _masks(m, n):
            instance = _check_graph(m, n, mask, stats)
            if max(m, n) <= 3 or m*n <= 10:
                _physical(*instance, stats, random)
    return stats


def _corners():
    d = Holes(2, 2, ((1, 0), (0, 1)))
    for invalid in (
        lambda: Holes(2, 2, ((0, 0), (0, 1))),
        lambda: Holes(3, 2, ((0, 0), (1, 0))),
        lambda: Holes(2, 3, ((2, 0),)),
        lambda: d.prices([Allocation(1, 0, ((0, 1),), (0,))]),
        lambda: d.prices([Allocation(1, 0, ((0, 0),), (1,))]),
        lambda: d.prices([Allocation(1, 0, ((0, 0),), (), (2,))]),
        lambda: d.prices([Allocation(1, 2, ((0, 0),), (0,))]),
    ):
        try:
            invalid()
        except ValueError:
            continue
        raise ArithmeticError("accepted invalid input")
    oracle = d.prices([])
    _need(oracle.exact() == 0 and not oracle.possible(-1), "empty ledger")
    _need(set(d.expand(oracle.word(0))) == {(0, 0), (1, 1)}, "empty side")
    d = Holes(5, 5, ((1, 4), (4, 1)))
    antichain = {(0, 4), (1, 3), (3, 1), (4, 0)}
    _need(all(not d.reaches(a, b) for a, b in permutations(antichain, 2)), "width witness")


if __name__ == "__main__":
    _corners()
    print(json.dumps(dict(exhaustive=_small(), scales=list(cases())), sort_keys=True, indent=2))
