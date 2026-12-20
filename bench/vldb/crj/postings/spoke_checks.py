"""Check all physical prefix pairs on a small stencil and the ordered bridge gap."""
from itertools import product
import json

from ..oracle.cut import minimum
from ..oracle.graph import Graph, offline
from ..workloads.families import Graph as Builder
from .guard_checks import _options
from .spoke_cut import SpokeCut
from .spokes import run


def _states(root, adj, width):
    # Construct these by literal adjacency slicing and a separate queue
    # simulation. Every state includes the end of an empty seed posting.
    neighbors = adj.get(root, [])
    complete = sum(v != root for v in neighbors) <= width
    states = []
    for length, reached, pending, *_ in _options(root, adj):
        first = [v for v in neighbors[:length] if v != root][:width]
        states.append((reached, bool(pending), first, complete and length > len(neighbors)))
    return states


def _available(s, t, left, right, facts):
    f, live_f, u, complete_f = left
    r, live_r, v, complete_r = right
    if not live_f or not live_r or f >> t & 1 or r >> s & 1 or f & r:
        return True
    for xs, ys, closed in ((u, [t], complete_f), ([s], v, complete_r), (u, v, complete_f and complete_r)):
        evidence = [facts.get(key) for key in product(xs, ys)]
        if True in evidence or (closed and evidence and all(value is False for value in evidence)):
            return True
    return False


def _verify(g, rows, plus, inverse, width, truth):
    counts, observed, paid = run(g, rows, plus, inverse, width)
    if observed != truth:
        raise ArithmeticError("incorrect spoke verdict")
    free = {p for p in rows if g.free(*p, plus) is not None}
    a, b = g.orient(inverse)
    states = {key: _states(key[1], a if key[0] == "f" else b, width) for key in paid}
    full = {key: len(value)-1 for key, value in states.items()}
    oracle = SpokeCut(g, truth, inverse, width, free, full)
    earlier, certificates = {}, {}
    cells = 0
    for pair, lo, hi in oracle.certificates():
        if lo != hi:
            raise ArithmeticError("incomplete full profile")
        s, t = pair
        for i, left in enumerate(states["f", s]):
            for j, right in enumerate(states["r", t]):
                expected = pair in free or _available(s, t, left, right, earlier)
                if expected != lo.decided(i, j):
                    raise ArithmeticError((pair, i, j, left, right, lo))
                cells += 1
        certificates[pair] = lo
        earlier[pair] = truth[pair]
    optimum = minimum(certificates).cost
    partial = SpokeCut(g, truth, inverse, width, free, paid).solve()
    if not (partial["exact"] and partial["lower"] == optimum and counts.rounds <= optimum <= counts.events):
        raise ArithmeticError("incorrect refinement or competitive bound")
    return optimum, cells, counts


def exhaustive():
    arcs = list(product(range(3), repeat=2))
    requests = [(1, 2), (0, 0), (1, 0), (0, 2)]
    cases = cells = less = yes = no = 0
    for mask in range(1 << len(arcs)):
        graph = Graph(range(3), [e for i, e in enumerate(arcs) if mask >> i & 1])
        for inv, plus, swap in product((False, True), repeat=3):
            rows = requests[::-1] if swap else requests
            truth = offline(graph, rows, plus, inv)
            ordinary = previous = minimum(truth.meeting).cost
            for width in (1, 4):
                optimum, n, counts = _verify(graph, rows, plus, inv, width, truth.decisions)
                if optimum > previous:
                    raise ArithmeticError("wider windows lost a proof")
                previous = optimum
                cases += 1
                cells += n
                less += optimum < ordinary
                yes += counts.rect_yes
                no += counts.rect_no
    return dict(cases=cases, prefix_pairs=cells, improvements=less, rect_yes=yes, rect_no=no)


def bridge(n, positive):
    if n < 2:
        raise ValueError("need at least two disjoint outer pairs")
    g = Builder()
    leaves, blockers = g.fresh(n), g.fresh(n)
    u, v = g.fresh(2)
    s, t = g.fresh(n), g.fresh(n)
    g.edges.update((x, u) for x in s)
    g.edges.update((v, y) for y in t)
    g.edges.update((u, y) for y in leaves)
    g.edges.update((x, v) for x in blockers)
    if positive:
        g.edges.add((u, v))
    return Graph(range(1, g.next_id), list(g.edges)), [(u, v), *zip(s, t)]


def gap(n, positive, width=1, late=False, inverse=False):
    graph, rows = bridge(n, positive)
    if late:
        rows = rows[1:]+rows[:1]
    if inverse:
        rows = [(t, s) for s, t in rows]
    truth = offline(graph, rows, True, inverse)
    ordinary = minimum(truth.meeting).cost
    c, seen, paid = run(graph, rows, True, inverse, width)
    if seen != truth.decisions:
        raise ArithmeticError("bridge changed the truth")
    bound = SpokeCut(graph, seen, inverse, width, set(), paid).solve()
    first = n+1 if positive else 2*n+1
    per = 2 if positive else 4
    baseline = first + n*(n+4 if positive else 2*n+3)
    expected = baseline if late else first + n*per
    if ordinary != baseline or not bound["exact"] or bound["lower"] != expected:
        raise ArithmeticError((n, positive, width, ordinary, expected, bound))
    if not late and (c.events != 2*first+n*per or (c.rect_yes if positive else c.rect_no) != n):
        raise ArithmeticError("wrong bridge schedule")
    return dict(n=n, positive=positive, width=width, late=late, ordinary=ordinary,
                optimum=expected, events=c.events, rect_no=c.rect_no, rect_yes=c.rect_yes)


def audit():
    return dict(exhaustive=exhaustive(), gaps=[
        gap(n, p, w, late) for n, p, w, late in product((4, 16, 64), (True, False), (1, 4), (False, True))
    ])


if __name__ == "__main__":
    print(json.dumps(audit(), indent=2, sort_keys=True))
