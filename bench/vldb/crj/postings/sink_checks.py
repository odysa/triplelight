"""Certify blind sink rows against every ordering on tiny directed graphs."""
from fractions import Fraction
from itertools import permutations, product
import json

from ..oracle.cut import Certificate, FREE, minimum
from ..oracle.graph import Graph, offline
from ..workloads.families import Graph as Builder
from .sink import run
from .spoke_checks import _available, _states


def orders(graph, rows, plus, inverse, width, *, cap=7, objective=minimum):
    """Literal prefix-pair enumeration with cached staircases per earlier set."""
    requests = list(dict.fromkeys(rows))
    if len(requests) > cap:
        raise ValueError("too many orders for tiny verification")
    if max((*graph.nodes, *(v for p in requests for v in p)), default=0) > 1023:
        raise ValueError("use tiny dense IDs for the bit-mask enumeration")
    truth = offline(graph, requests, plus, inverse).decisions
    a, b = graph.orient(inverse)
    left = {s: _states(s, a, width) for s in {s for s, _ in requests}}
    right = {t: _states(t, b, width) for t in {t for _, t in requests}}
    cache = {}

    def certificate(before, pair):
        if graph.free(*pair, plus) is not None:
            return FREE
        facts = {p: truth[p] for p in before}
        s, t = pair
        points = []
        for i, f in enumerate(left[s]):
            for j, r in enumerate(right[t]):
                if _available(s, t, f, r, facts):
                    if not points or j < points[-1][1]:
                        points.append((i, j))
                    break
        return Certificate(tuple(points))

    for order in permutations(requests):
        certs = {}
        for pair in order:
            key = (frozenset(certs), pair)
            if key not in cache:
                cache[key] = certificate(certs, pair)
            certs[pair] = cache[key]
        yield order, objective(certs)


def check(graph, rows, plus, inverse, width, *, solo=False):
    truth = offline(graph, rows, plus, inverse).decisions
    ledger = []

    def charge(component, tokens):
        if not component or len(tokens) != len(set(tokens)):
            raise ArithmeticError("bad component charge")
        ledger.append(tokens)

    c, observed = run(graph, rows, plus, inverse, width, charge=charge, solo=solo)
    flat = [token for group in ledger for token in group]
    if (truth != observed or len(flat) != c.events or len(flat) != len(set(flat))
            or len(ledger) != c.rounds or max(map(len, ledger), default=0) != c.max_roots
            or c.probes > c.visits*width*(width+2)):
        raise ArithmeticError("incorrect answers or reused tokens")
    costs = []
    observed_cost = None
    for order, optimum in orders(graph, rows, plus, inverse, width):
        costs.append(optimum.cost)
        if order == tuple(observed):
            observed_cost = optimum.cost
        for group in ledger:
            if not any((optimum.forward if role == "f" else optimum.reverse)[v] >= rank
                       for role, v, rank in group):
                raise ArithmeticError("a feasible order escaped a live row")
    best = min(costs)
    if not c.rounds <= best <= observed_cost <= c.events <= c.max_roots*best:
        raise ArithmeticError("blind scheduling bound violated")
    return c, best, len(costs)


def exhaustive(n_nodes, requests, fixed, arcs, *, solo=False):
    n = plans = rows = cycles = width_seen = 0
    worst = Fraction()
    for mask in range(1 << len(arcs)):
        graph = Graph(range(n_nodes), fixed + [a for i, a in enumerate(arcs) if mask >> i & 1])
        for inv, plus, width in product((False, True), (False, True), (1, 4)):
            c, optimum, count = check(graph, requests, plus, inv, width, solo=solo)
            n += 1
            plans += count
            cycles += c.cycle_rounds
            rows += c.rounds
            width_seen = max(width_seen, c.max_roots)
            worst = max(worst, Fraction(c.events, optimum or 1))
    return dict(instances=n, orders=plans, charged_rows=rows, cycle_rows=cycles,
                max_roots=width_seen, largest_ratio=str(worst))


def wheel(k, length, winner):
    """The final edge of one posting is the only route outside the cycle."""
    if not (2 <= k <= length and 0 <= winner < k):
        raise ValueError("need 2 <= k <= length and a valid winner")
    g = Builder()
    blockers = g.fresh(k*length)
    cycle = g.fresh(k)
    leaves = [g.fresh(length-2) for _ in range(k)]
    t, sink = g.fresh(2)
    g.edges.update((v, t) for v in blockers)
    for i, h in enumerate(cycle):
        g.edges.add((h, cycle[(i+1) % k]))
        g.edges.update((h, v) for v in leaves[i])
        g.edges.add((h, t if i == winner else sink))
    return Graph(range(1, g.next_id), list(g.edges)), [(s, t) for s in cycle]


def hidden(k, length, width):
    before = None
    for winner in range(k):
        graph, rows = wheel(k, length, winner)
        postings = [graph.forward[s] for s, _ in rows]
        target = rows[0][1]
        images = [p[:-1] for p in postings] + [graph.reverse[target][:k*length]]
        if (before is not None and before != images) or any(len(p) != length for p in postings):
            raise ArithmeticError("revealing or short posting")
        before = images
        if [p[-1] == target for p in postings] != [i == winner for i in range(k)]:
            raise ArithmeticError("hidden winner changed")
        c, observed = run(graph, rows, True, False, width)
        if (not all(observed.values()) or c.rounds != k+length-1 or c.max_roots != k+1
                or c.events != 2*k+(k+1)*(length-1) or c.cycle_rounds != length-1):
            raise ArithmeticError("incorrect cycle accounting")
    return dict(k=k, length=length, width=width, optimum=k+length-1,
                events=c.events, rounds=c.rounds, max_roots=c.max_roots,
                ratio=str(Fraction(c.events, c.rounds)),
                randomized_lower=str(Fraction((k+1)*length, 2*c.rounds)))


def audit(*, solo=False):
    tiny = exhaustive(3, [(1, 2), (0, 0), (1, 0), (0, 2)], [], list(product(range(3), repeat=2)), solo=solo)
    joint = exhaustive(4, [(0, 2), (1, 3)], [(0, 1), (1, 0), (2, 3), (3, 2)],
                       [(i, i) for i in range(4)] + list(product((0, 1), (2, 3))), solo=solo)
    result = dict(exhaustive=tiny, coupled_cycles=joint)
    if not solo:
        result["wheels"] = [hidden(k, k*k, w) for k, w in product((2, 4, 8, 16), (1, 4))]
    return result


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--solo", action="store_true")
    print(json.dumps(audit(solo=parser.parse_args().solo), indent=2, sort_keys=True))
