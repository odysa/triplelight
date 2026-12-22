"""Literal graph, two-chain cardinality and event order oracles for scattered support."""
from collections import Counter
from functools import cache
from itertools import combinations, product
import json
from random import Random

from .lifetime_chains import Object, partners
from .lifetime_chains_checks import _ancestors, _literal, _need, _paths
from .lifetime_pair import pair
from .lifetime_routes import routes
from .lifetime_scattered import Scattered
from .lifetime_scattered_cases import cases
from .lifetime_shared import Allocation


def _grids():
    stats = Counter()
    for m, n in product(range(1, 4), repeat=2):
        cells = tuple(product(range(m), range(n)))
        for state in product(range(3), repeat=len(cells)):
            missing = {v for v, bit in zip(cells, state) if bit == 1}
            selected = {v for v, bit in zip(cells, state) if bit == 2}
            real = [v for v in cells if v not in missing]
            reach = _ancestors(partners(real)[0])
            rank = {v: i for i, v in enumerate(real)}
            incoming, ids = routes(m, n, missing, selected)
            lifted = _ancestors(incoming)
            _need(ids.keys() == selected, "missing marked vertex")
            for u, v in product(selected, repeat=2):
                _need((rank[u] in reach[rank[v]]) == (ids[u] in lifted[ids[v]]),
                      "wrong compressed arc reachability")
            stats.update(grids=1, comparisons=len(ids)**2)
    return stats


def _chains(n, reach):
    chains = []
    for mask in range(1 << n):
        points = [j for j in range(n) if mask >> j & 1]
        if all(i in reach[j] for i, j in zip(points, points[1:])):
            chains.append(mask)
    return chains


def _packings():
    stats = Counter()
    for n in range(1, 6):
        edges = tuple(combinations(range(n), 2))
        for arcs in range(1 << len(edges)):
            incoming = [[] for _ in range(n)]
            for k, (u, v) in enumerate(edges):
                if arcs >> k & 1:
                    incoming[v].append(u)
            reach = _ancestors(incoming)
            chains = _chains(n, reach)
            united = {a | b for a, b in product(chains, repeat=2)}
            stats["graphs"] += 1
            for mask in range(1 << n):
                target = {v for v in range(n) if mask >> v & 1}
                answer = pair(incoming, target)
                used = [x for arm in answer for x in arm]
                _need(sorted(used) == sorted(target), "not a partition")
                _need(all(sum(1 << v for v in arm) in chains for arm in answer), "bad chain")
                _need(all(i in reach[j] for arm in answer for i, j in zip(arm, arm[1:])),
                      "chain out of order")
                optimum = max((u & mask).bit_count() for u in united)
                _need(len(answer)-2 == len(target)-optimum, "suboptimal packing")
                stats["marked_sets"] += 1
    # The unique longest chain is 0,1,3,5. Committing to it strands 2 and 4.
    trap = ((), (0,), (), (1, 2), (1,), (3,))
    receipt = {}
    pair(trap, range(6), stats=receipt)
    _need(receipt == dict(longest=4, covered=6, singletons=0), "failed rerouting")
    return stats


def _fees(cells, ends, reach, random, *, every=False):
    if every:
        for (axis, i), cell in ends.items():
            valid = sorted(reach[cell])
            vertex = random.choice(valid)
            rows, cols = ((i,), ()) if not axis else ((), (i,))
            cost = random.randrange(1, 7)
            yield (Allocation(cost, 0, (cells[vertex],), rows, cols),
                   Object(cost, 0, (vertex,), (cell,)))
    for _ in range(random.randrange(1, 9)):
        chosen = random.sample(list(ends), random.randrange(1, min(4, len(ends))+1))
        owners = tuple({ends[o] for o in chosen})
        allowed = sorted(set().union(*(reach[v] for v in owners)))
        first = tuple(random.sample(allowed, random.randrange(1, min(4, len(allowed))+1)))
        fee = random.randrange(1, 9)
        residue = random.randrange(fee+1)
        obj = Object(fee, residue, first, owners)
        yield (Allocation(fee, residue, tuple(cells[x] for x in first),
                          tuple(i for s, i in chosen if s == 0),
                          tuple(i for s, i in chosen if s == 1)), obj)


def _physical():
    stats, random = Counter(), Random(9917)
    for m, n in product(range(1, 4), repeat=2):
        all_cells = tuple(product(range(m), range(n)))
        for bits in range(1, 1 << len(all_cells)):
            cells = [p for j, p in enumerate(all_cells) if bits >> j & 1]
            selected = {p: i for i, p in enumerate(cells)}
            holes = set(all_cells)-selected.keys()
            incoming, ends = partners(cells)
            reach = _ancestors(incoming)
            orders = set(_paths(incoming))
            stats["supports"] += 1
            for k in range(4):
                costs, oracle = zip(*_fees(cells, ends, reach, random, every=k == 0))
                optimum = min(_literal(order, oracle) for order in orders)
                d = Scattered(m, n, holes, costs)
                planner = d.prices()
                _need(planner.exact() == optimum, "wrong literal peak")
                for cap in range(sum(x.size for x in costs)+1):
                    word = planner.word(cap)
                    stats["budgets"] += 1
                    _need((word is not None) == (cap >= optimum), "wrong budget")
                    if word is None:
                        continue
                    order = tuple(selected[v] for v in d.expand(word))
                    _need(order in orders and _literal(order, oracle) <= cap,
                          "bad physical expansion")
                    stats["replays"] += 1
                stats.update(profiles=1, orders=len(orders))
    return stats


def _ideal(incoming, objects):
    """Exhaust all physical ideals and charge acquisitions before terminal refunds."""
    fees = [(sum(1 << v for v in obj.triggers), sum(1 << v for v in obj.owners),
             obj.size, obj.size-obj.keep) for obj in objects]
    paths = [sum(1 << u for u in prev) for prev in incoming]
    full = (1 << len(paths))-1

    @cache
    def best(done):
        if done == full:
            return 0
        answer = None
        for i, need in enumerate(paths):
            if done >> i & 1 or need & ~done:
                continue
            nxt = done | (1 << i)
            peak = sum((cost if start & nxt else 0) - (0 if stop & ~done else drop)
                       for start, stop, cost, drop in fees)
            trial = max(peak, best(nxt))
            if answer is None or trial < answer:
                answer = trial
        return answer

    result = best(0)
    states = best.cache_info().currsize
    best.cache_clear()
    return result, states


def _blocks():
    stats, random = Counter(), Random(16609)
    for group in (2, 3, 4):
        n = 2*group
        holes = {(i, j) for i, j in product(range(n), repeat=2) if i//group == j//group}
        cells = [v for v in product(range(n), repeat=2) if v not in holes]
        pos = {v: j for j, v in enumerate(cells)}
        incoming, ends = partners(cells)
        reach = _ancestors(incoming)
        for _ in range(5):
            costs, oracle = zip(*_fees(cells, ends, reach, random, every=True))
            d = Scattered(n, n, holes, costs)
            planner = d.prices()
            _need(planner.layout() == (group**2, 2*group*(group-1)), "wrong residual DAG")
            _need(len(d.parts) == 2*group, "wrong residual cardinality")
            correct, states = _ideal(incoming, oracle)
            _need(planner.exact() == correct, "physical ideals")
            order = tuple(pos[p] for p in d.expand(planner.word(correct)))
            seen = set()
            for v in order:
                _need(v not in seen and seen.issuperset(incoming[v]), "bad order")
                seen.add(v)
            _need(len(seen) == len(cells) and _literal(order, oracle) == correct, "bad price")
            stats.update(templates=1, states=states)
    return stats


def _validation():
    free = Scattered(3, 1, {(1, 0)}, [])
    _need(free.prices().exact() == 0 and list(free.expand(())) == [(0, 0), (2, 0)],
          "empty ledger and omitted row")
    for holes, ticket in (
        ({(1, 0), (1, 1)}, Allocation(1, 0, ((0, 0),), (1,))),
        ({(1, 0)}, Allocation(1, 0, ((1, 0),), (1,))),
        ({(1, 0), (0, 1)}, Allocation(1, 0, ((1, 1), (0, 0)), (1,))),
        ({(3, 0)}, Allocation(1, 0, ((0, 0),), (0,))),
        (set(), Allocation(1, 0, ((0, 0),))),
    ):
        try:
            Scattered(2, 2, holes, [ticket]).prices()
        except ValueError:
            continue
        raise ArithmeticError("accepted invalid ticket")


if __name__ == "__main__":
    _validation()
    report = dict(routes=_grids(), packing=_packings(), literal=_physical(),
                  ideals=_blocks(), scale=cases())
    print(json.dumps(report, sort_keys=True, indent=2))
