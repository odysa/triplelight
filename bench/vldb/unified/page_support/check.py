"""Replay page-support bounds against exact optima and direct layouts."""

import json
import sys
from collections import Counter
from itertools import combinations, product
from fractions import Fraction
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bound import SCALE, Problem, cube_root, keys, proposals, pure
from oracle import optimum
from lift import active, curve, layers, scores
from tilings import examples


def require(p, *details):
    if not p:
        raise ValueError(details)


def workloads(edges):
    prefixes = set(q for e in edges for q in keys(e))
    yield "uniform", dict.fromkeys(prefixes, 1)
    yield "skew", {q: (2, 5, 13)[q[0]] + 7 * q[1] + q[2] for q in prefixes}
    yield "holes", {q: (7 * q[0] + 8 * q[1] + q[2]) % 4 for q in prefixes}


def check_small(order):
    cube = tuple(product(range(2), repeat=3))
    statistics = Counter()
    for n in range(1, order + 1):
        for relation in combinations(cube, n):
            statistics["graphs"] += 1
            for capacity in range(1, n + 1):
                for kind, w in workloads(relation):
                    problem = Problem(relation, capacity, w)
                    best = optimum(relation, w, capacity)
                    statistics["frontiers"] += 1
                    candidates = dict(proposals(problem))
                    # Uneven integer budgets, independent of both optimizers.
                    custom = {}
                    for q, weight in w.items():
                        t = (q[0] + 1) * weight * SCALE // 5
                        custom[q] = (t, (weight * SCALE - t) // (1 + q[1] + q[2]))
                    candidates["custom"] = custom
                    # Keep the uneven diagnostic split separate from proposals.
                    support = layers(problem, range(len(best)))
                    costs = {k: list(curve(problem, active(v))) for k, v in candidates.items()}
                    tiny = {k: list(curve(problem, active(v), tiny=True)) for k, v in candidates.items()}
                    for extra, exact in enumerate(best):
                        old, lifted, small = {}, {}, {}
                        for name, split in candidates.items():
                            crude = problem.lower(split, extra)
                            new = costs[name][extra]
                            discrete = tiny[name][extra]
                            require(0 <= crude <= new <= discrete <= exact, relation,
                                    kind, capacity, extra, name, crude, new, discrete, exact)
                            if name != "custom":
                                old[name], lifted[name], small[name] = crude, new, discrete
                            statistics["improved_individual"] += int(new > crude)
                        layer = support[extra]
                        require(0 <= layer <= exact, layer, relation, kind, capacity, extra, exact)
                        stages = (
                            ("capacity", old["capacity"]),
                            ("original", max(old.values())),
                            ("lifted", max(lifted.values())),
                            ("small", max(small.values())),
                            ("with_layers", max(max(small.values()), layer)),
                        )
                        require(stages[0][1] <= layer)
                        statistics["budgets"] += 1
                        statistics["certificates"] += 3 * len(candidates) + 1
                        statistics["strict_replica_gain"] += int(exact < best[0])
                        last = 0
                        for name, lower in stages:
                            require(last <= lower <= exact)
                            statistics[name + "_sharp"] += int(lower == exact)
                            statistics[name + "_better"] += int(lower > last)
                            statistics[name + "_miss_by"] += exact - lower
                            last = lower
    return dict(statistics)


def validate_roots():
    for x in [*range(1025), (1 << 53) - 1, (1 << 107) + 99, (1 << 1024) - 1]:
        require(cube_root(x**3) == x)
        require(cube_root((x + 1) ** 3 - 1) == x)


def rejected():
    p = Problem([(1, 2, 3)], 1)
    q = (0, 1, 2)
    for bad in (
        lambda: Problem([(0, 0, 0)], 0),
        lambda: Problem([(1, 1)], 3),
        lambda: Problem([(0, 1, 2)], 1, {q: 1}),
        lambda: Problem([(1, 2, 3)], 1, {q: -1}),
        lambda: Problem([(1, 2, 3)], 1, {q: True}),
        lambda: p.lower({}),
        lambda: p.lower(dict.fromkeys(p.weight, (0, SCALE + 1))),
        lambda: p.lower(dict.fromkeys(p.weight, (-1, SCALE))),
        lambda: p.lower(pure(p, "pairs"), -1),
        lambda: next(curve(p, {})),
        lambda: next(curve(p, dict.fromkeys(p.weight, False))),
        lambda: next(curve(p, dict.fromkeys(p.weight, SCALE + 1))),
        lambda: layers(p, [1, -1]),
    ):
        try:
            bad()
        except ValueError:
            continue
        raise ValueError("invalid input accepted")
    require(Problem([(1, 2, 3)] * 2, 2).edges == ((1, 2, 3),))
    require(Problem([], 1).lower({}) == 0)


def spatial():
    """A disjoint cube, one-predicate square and sparse tail. Page capacity 64."""
    pages = []
    for start in product((0, 4), repeat=3):
        pages.append(list(product(*(range(x, x + 4) for x in start))))
    for a, b in product(range(100, 132, 8), repeat=2):
        pages.append(list(product(range(a, a + 8), [100], range(b, b + 8))))
    pages.append([(v, v, v) for v in range(300, 336)])
    relation = [e for page in pages for e in page]
    require(len(set(relation)) == len(relation) == 1572)
    require(max(map(len, pages)) == 64)
    # The square requests forward and reverse adjacency, no SO searches.
    weights = {q: 1 for e in relation for q in keys(e) if not (e[1] == 100 and q[0] == 2)}
    p = Problem(relation, 64, weights)
    visited = sum(sum(weights.get(q, 0) for q in {q for e in page for q in keys(e)})
                  for page in pages)
    prices = dict(proposals(p))
    lower = {k: p.lower(v) for k, v in prices.items()}
    require(visited == 384 + 256 + 108, visited)
    require(max(lower.values()) == visited, lower)
    require(max(lower["capacity"], lower["triangle"], lower["pairs"]) < visited)
    return dict(edges=len(relation), capacity=64, pages=len(pages),
                layout=visited, certificates=lower)


def mixed():
    # The centre can serve both length-two lists on different pages after
    # one duplicate. A capacity floor alone misses this trade on the left.
    case = ((0, 0, 0), (0, 0, 1), (0, 1, 0))
    p = Problem(case, 2)
    best = optimum(case, p.weight, p.capacity)
    require(best == [8] + [7] * 6, best)
    return {k: [p.lower(v, i) for i in range(3)] for k, v in proposals(p)}


def replica():
    # All pairs requested. For 32^3 triples, compare the certificates
    # as the allowed number of extra copies goes from zero to two per edge.
    n = 32**3
    p = Problem(product(range(32), repeat=3), 64)
    rows = {}
    budgets = (0, n // 2, n, 3 * n // 2, 2 * n)
    for name, prices in proposals(p):
        value, discounts = p.certificate(prices)
        rows[name] = [(value - sum(discounts[:r]) + 2 * SCALE - 1) // (2 * SCALE) for r in budgets]
    require(rows["triangle"][0] == 3 * n // 4)
    require(rows["balanced_discounts"][2] > max(rows[k][2] for k in ("pairs", "triangle", "capacity")))
    tight = list(curve(p, active(pure(p, 'triangle'))))
    rows["raised_uniform"] = [tight[r] for r in budgets]
    require(rows["raised_uniform"][2] == n * 17 // 64)
    return dict(budgets=budgets, bounds=rows)


def raised_checks():
    compared = 0
    for cap in (1, 2, 3, 4, 5, 6, 7, 8, 14, 21, 23, 52, 64, 97, 1041):
        for a in range(33):
            for b in range(a + 1):
                for c in range(b + 1):
                    x, y, z = scores((a, c, b), cap)
                    require(x - y >= y - z >= 0 and z == a + b + c)
                    require(y == min(k + scores((u, v, 0), cap)[0]
                                     for k, u, v in ((a, b, c), (b, c, a), (c, a, b))))
                    compared += 1
    return compared


def fallback():
    # Seven corners of a cube disprove independent rounding of side lengths.
    sample = list(product(range(2), repeat=3))[:-1]
    p = Problem(sample, 7)
    paid = len(p.weight)
    tile = min((Fraction(1, i) + Fraction(1, j) + Fraction(1, k), i, j, k)
               for i, j, k in product(range(1, 8), repeat=3) if i * j * k <= 7)
    _, i, j, k = tile
    require(paid == 12 and 7 * (i * j + i * k + j * k) > paid * i * j * k)
    lifted = next(curve(p, active(pure(p, "triangle"))))
    require(lifted <= paid)
    return dict(actual=paid, certified=lifted, invalid_integer_rectangle=[i, j, k])


def local_cap():
    # A 3-item corner. A proposed per-key capacity cap would overprice it.
    sample = [(0, 0, 0), (0, 0, 1), (0, 1, 0)]
    w = {(0, 0, 0): 1, (2, 0, 0): 1}
    p = Problem(sample, 3, w)
    exact = optimum(sample, p.weight, 3)[0]
    require(exact == 2 and next(curve(p, active(pure(p, "triangle")))) == 2)
    require(4 > 3 * (exact - 1) ** 2)
    return dict(actual=exact, invalid="1+2/sqrt(3)")


def main():
    require(sys.argv[1:] in ([], ["--full"]))
    full = bool(sys.argv[1:])
    validate_roots()
    rejected()
    receipt = dict(price_checks=raised_checks(), rectangle=fallback(), local_cap=local_cap(),
                   tilings=examples(),
                   oracle=check_small(4 if full else 3), replicas=replica(),
                   mixed=mixed(), spatial=spatial())
    print(json.dumps(receipt, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
