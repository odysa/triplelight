"""Finite checks for advised chronological ordering and the width-two reduction."""
from itertools import combinations, permutations, product
import json

from ..oracle.graph import Graph
from ..workloads.families import Graph as Builder
from .sink_checks import orders, wheel
from .spoke_cut import SpokeCut
from .spoke_order import width_one
from .spokes import run


def advised(graph, sources, target, plus, inverse, *, compare_all=True):
    best = width_one(graph, sources, target, plus, inverse)
    rows = [(s, target) for s in best.order]
    stats, facts, paid = run(graph, rows, plus, inverse, 1)
    free = {p for p in rows if graph.free(*p, plus) is not None}
    allocation = {("f", s): x for s, x in best.forward.items()}
    allocation["r", target] = best.reverse
    audit = SpokeCut(graph, facts, inverse, 1, free, allocation)
    for (s, _), _, witnessed in audit.certificates():
        if not witnessed.decided(best.forward[s], best.reverse):
            raise ArithmeticError("advised lengths fail to prove the chosen order")
    bound = SpokeCut(graph, facts, inverse, 1, free, paid).solve()
    if not bound["exact"] or bound["lower"] != best.cost or stats.events > 2*best.cost:
        raise ArithmeticError("order or advised allocation is incorrect")
    if not any(facts.values()) and stats.events != 2*best.cost:
        raise ArithmeticError("incorrect all-negative paired work")
    if compare_all:
        costs = []
        for perm, plan in orders(graph, rows, plus, inverse, 1):
            costs.append(plan.cost)
        if best.cost != min(costs):
            raise ArithmeticError("a different order is cheaper")
    return dict(optimum=best.cost, paired=stats.events, profiles=best.profile_events,
                changes=best.changes, cycles=best.cycles)


def exhaustive():
    arcs = list(product(range(3), repeat=2))
    instances = nonempty_cycles = 0
    for mask in range(1 << len(arcs)):
        graph = Graph(range(3), [a for i, a in enumerate(arcs) if mask >> i & 1])
        for target, inverse, plus in product(range(3), (False, True), (True, False)):
            best = advised(graph, range(3), target, plus, inverse)
            instances += 1
            nonempty_cycles += bool(best["cycles"])
    return dict(instances=instances, orders=6*instances, with_cycles=nonempty_cycles)


def gadget(n, edges):
    """Directed binary fan-out paths replace unbounded incidence lists."""
    adj = [set() for _ in range(n)]
    if n < 2 or any(not 0 <= i < j < n for i, j in edges):
        raise ValueError("expected ordered undirected edges on at least two vertices")
    for i, j in edges:
        adj[i].add(j)
        adj[j].add(i)
    pending, reached = [0], {0}
    for i in pending:
        pending.extend(adj[i] - reached)
        reached.update(adj[i])
    if len(reached) != n:
        raise ValueError("expected a connected graph")
    g = Builder()
    roots, leaves = g.fresh(n), []
    core = roots.copy()
    for i, endpoints in enumerate(adj):
        here, neighbors = roots[i], sorted(endpoints)
        for v in neighbors[:-2]:
            child, = g.fresh(1)
            core.append(child)
            g.edges.update(((here, roots[v]), (here, child)))
            here = child
        g.edges.update((here, roots[v]) for v in neighbors[-2:])
        if len(neighbors) == 1:
            leaf, = g.fresh(1)
            leaves.append(leaf)
            g.edges.add((here, leaf))
    t, = g.fresh(1)
    full = 3*len(core)+len(leaves)
    blockers = len(core)*full+len(leaves)+1
    g.edges.update((v, t) for v in g.fresh(blockers))
    return Graph(range(1, g.next_id), list(g.edges)), core, leaves, t, full


def cover(n, edges, width):
    graph, core, leaves, t, full = gadget(n, edges)
    if len(core) > 6:
        raise ValueError("only exhaust small gadgets")
    tau = next(k for k in range(n+1) if any(
        all(i in selected or j in selected for i, j in edges) for selected in combinations(range(n), k)))
    predicted = len(leaves) + 3*len(core) + (full-3)*tau
    costs = []
    for perm in permutations(core):
        rows = [(s, t) for s in leaves+list(perm)]
        stats, answers, paid = run(graph, rows, True, False, width)
        plan = SpokeCut(graph, answers, False, width, set(), paid).solve()
        before = set(leaves)
        bad = 0
        for v in perm:
            bad += not before.issuperset(graph.forward[v])
            before.add(v)
        expected = len(leaves)+3*len(core)+(full-3)*bad
        if any(answers.values()) or not plan["exact"] or expected != plan["lower"] or stats.events != 2*expected:
            raise ArithmeticError("directional or paired cost mismatch")
        costs.append(expected)
    if min(costs) != predicted:
        raise ArithmeticError("minimum vertex cover projection failed")
    return dict(n=n, edges=edges, width=width, rank=full, optimum=predicted,
                cover=tau, permutations=len(costs), worst=max(costs))


def audit():
    examples = [(2, [(0, 1)]), (3, [(0, 1), (1, 2)]),
                (3, [(0, 1), (0, 2), (1, 2)]), (4, [(0, 1), (0, 2), (0, 3)]),
                (4, [(0, 1), (1, 2), (2, 3), (0, 3)])]
    advice = []
    for k in (2, 4, 8, 16):
        g, rows = wheel(k, k*k, k-1)
        case = advised(g, [s for s, _ in rows], rows[0][1], True, False, compare_all=False)
        advice.append(dict(k=k, **case))
    return dict(exhaustive=exhaustive(), selected=advice, gadgets=[
        cover(n, e, w) for n, e in examples for w in (2, 4)])


if __name__ == "__main__":
    print(json.dumps(audit(), indent=2, sort_keys=True))
