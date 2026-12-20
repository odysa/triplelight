"""Independent finite checks for the paced, first-nonseed helper policy."""
from itertools import combinations, product
import json

from ..oracle.graph import Graph, offline
from .exhaustive import DEMANDS
from .guard_checks import _options
from .guards import exact
from .relay import INTERVALS, run
from .relay_cases import restart, tight, vertex_cover


def _brute(graph, inverse):
    # Mask options use literal queues. The first discovery other than
    # the seed, if any, is always a direct neighbor of the seed.
    choices, first = {}, {}
    upper = []
    for i, adj in enumerate(graph.orient(inverse)):
        total = 0
        for root in sorted({p[i] for p in DEMANDS}):
            choices[i, root] = _options(root, adj)
            total += len(choices[i, root])-1
            for h in adj.get(root, ()):
                if h != root:
                    first[i, root] = h
                    choices[i, h] = _options(h, adj)
                    break
        upper.append(total)

    best = dict.fromkeys(product((False, True), repeat=2), min(upper))
    order, state = list(choices), {}
    tried = 0

    def accepts(i, root, goal):
        _, seen, pending, *_ = state[i, root]
        if not pending or seen >> goal & 1:
            return True
        h = first.get((i, root))
        return h is not None and seen >> h & 1 and state[i, h][1] >> goal & 1

    def visit(pos, cost):
        nonlocal tried
        if pos < len(order):
            key = order[pos]
            for option in choices[key]:
                if cost + option[0] >= best[True, False]:
                    break  # Plus without meetings gives the largest incumbent.
                state[key] = option
                visit(pos+1, cost+option[0])
            return
        tried += 1
        for (plus, meet), incumbent in best.items():
            if cost >= incumbent:
                continue
            if all((not plus and s == t) or accepts(0, s, t) or accepts(1, t, s)
                   or (meet and state[0, s][1] & state[1, t][1]) for s, t in DEMANDS):
                best[plus, meet] = cost

    visit(0, 0)
    return best, tried


def exhaustive():
    arcs = list(product(range(3), repeat=2))
    cases = vectors = assisted = gains = 0
    for mask in range(1 << len(arcs)):
        graph = Graph(range(3), [a for i, a in enumerate(arcs) if mask >> i & 1])
        for inv in (False, True):
            expected, tries = _brute(graph, inv)
            vectors += tries
            for plus in (True, False):
                truth = offline(graph, DEMANDS, plus, inv).decisions
                for meeting in (False, True):
                    plan = exact(graph, DEMANDS, plus, inv, meeting=meeting, guard="none", relay="first")
                    if plan.cost != expected[plus, meeting]:
                        raise ArithmeticError((mask, inv, plus, meeting, plan, expected))
                    cases += 1
                    gains += plan.cost < plan.direct
                    for mode, interval in INTERVALS.items():
                        if meeting == mode.endswith("-paired"):
                            continue
                        counts, answers = run(graph, DEMANDS, plus, inv, mode)
                        if answers != truth or not plan.cost <= counts.events:
                            raise ArithmeticError((mask, inv, plus, mode, counts))
                        counts.check(interval, plan.direct, plan.cost)
                        assisted += 1
    return dict(cases=cases, tested_vectors=vectors, opt_gains=gains, schedules=assisted)


def sharp(k, mode):
    d = INTERVALS[mode]
    graph, rows = tight(k, d)
    plan = exact(graph, rows, True, False, meeting=not mode.endswith("-paired"), guard="none", relay="first")
    counts, answers = run(graph, rows, True, False, mode)
    counts.check(d, plan.direct, plan.cost)
    if (not all(answers.values()) or (plan.direct, plan.cost) != (d*k+1, k+1)
            or counts.events != (2*d+2)*k+2):
        raise ArithmeticError("sharp example no longer hits both bounds")
    return dict(k=k, mode=mode, basic=plan.direct, first=plan.cost, events=counts.events, rounds=counts.rounds)


def carry(n, mode):
    d = INTERVALS[mode]
    if d < 2:
        raise ValueError("requires nontrivial pacing")
    graph, rows = restart(n)
    counts, answers = run(graph, rows, True, False, mode)
    # Each pivot exposes the forward helper at most once. The common
    # reverse helper can only deliver its own empty list end.
    bare = run(graph, rows, True, False, "relay-meeting")[0]
    if not all(answers.values()) or bare.relayed or bare.events != 2*n*(n+1):
        raise ArithmeticError("unexpected early answer")
    counts.check(d, n*(n+1), 2*n)
    return dict(n=n, mode=mode, first_upper=2*n, carried=counts.events,
                restarted_principals=bare.events)


def cover(n, edges, k, meeting):
    graph, rows, budget = vertex_cover(n, edges, k)
    plan = exact(graph, rows, True, False, meeting=meeting, guard="none", relay="first")
    feasible = any(all(i in chosen or j in chosen for i, j in edges)
                   for chosen in combinations(range(n), k))
    if (plan.cost <= budget) != feasible:
        raise ArithmeticError("vertex cover threshold disagrees with exact solver")
    return dict(n=n, edges=edges, k=k, budget=budget, meeting=meeting,
                optimum=plan.cost, cuts=plan.branches, cover=feasible)


def audit():
    covers = [(3, [(0, 1), (1, 2), (0, 2)]), (4, [(0, 1), (1, 2), (2, 3), (0, 3)]),
              (4, [(0, 1), (0, 2), (0, 3)]), (4, [(0, 1), (2, 3)])]
    return dict(exhaustive=exhaustive(),
                tight=[sharp(k, m) for m in INTERVALS for k in (1, 8, 128)],
                carry=[carry(n, m) for m, d in INTERVALS.items() if d > 1 for n in (4, 16, 64)],
                cover=[cover(n, e, k, meeting) for n, e in covers
                       for k in (1, 2) for meeting in (False, True)])


if __name__ == "__main__":
    print(json.dumps(audit(), indent=2, sort_keys=True))
