"""Small public stress families for independent delivery and closed-set proofs."""
from dataclasses import dataclass
from itertools import combinations, product
import json

from ..oracle.graph import Graph
from ..workloads.families import Graph as Builder
from .exhaustive import DEMANDS
from .guards import exact


@dataclass
class Reduction:
    graph: Graph
    demands: list
    bound: int
    size: int
    copies: int = 0


def _check(n, sets, k):
    if not (n > 0 and 1 <= k <= len(sets) and all(sets) and set().union(*sets) == set(range(n))):
        raise ValueError("nonempty covering family on range(n) and 1 <= k <= m required")


def reduce_cover(n, sets, k):
    """All-negative DAG reduction, including a private tail per candidate."""
    _check(n, sets, k)
    leaves = k*(3*n+9)//2 + 1
    increment = 2*leaves + 3*n+9
    copies = k*increment//2 + 1
    bound = 2*n*copies + len(sets) + k*increment
    g = Builder()
    hub, t, sink = g.fresh(3)
    elements = g.fresh(n)
    g.edges.update((u, hub) for u in elements)
    g.edges.update((hub, v) for v in g.fresh(leaves))
    g.edges.update((w, t) for w in g.fresh(bound+1))
    demands = []
    for subset in sets:
        h, z = g.fresh(2)
        g.edges.update((h, elements[i]) for i in subset)
        g.path([h, *g.fresh(4)])
        g.edges.add((z, sink))  # Active, with exactly one reverse event.
        demands.append((h, z))
    for u in elements:
        for s in g.fresh(copies):
            g.edges.add((s, u))
            demands.append((s, t))
    return Reduction(Graph(range(1, g.next_id), list(g.edges)), demands, bound, leaves, copies)


def positive_cover(n, sets, k):
    """All-positive DAG with candidate roots as the only possible relays."""
    _check(n, sets, k)
    m = len(sets)
    slack = k*(n+3) + m+3 + 3*n*m
    length = slack//2 + 1
    g = Builder()
    starts = g.fresh(n)
    helpers = g.fresh(m)
    z, = g.fresh(1)
    chain = g.fresh(length+1)
    targets = g.fresh(n)
    p, = g.fresh(1)
    for h, subset in zip(helpers, sets):
        g.edges.update((starts[i], h) for i in subset)
    g.edges.update((h, chain[0]) for h in helpers + [z])
    g.path(chain)
    g.edges.update((chain[-1], t) for t in targets + [p])
    demands = [(h, p) for h in helpers + [z]] + list(zip(starts, targets))
    return Reduction(Graph(range(1, g.next_id), list(g.edges)), demands, 2*length*(k+1)+slack, length)


def reduced(n, sets, k, *, positive=False, **rules):
    case = (positive_cover if positive else reduce_cover)(n, sets, k)
    plan = exact(case.graph, case.demands, True, False, **rules)
    truth = any(set().union(*selection) == set(range(n)) for selection in combinations(sets, k))
    if truth != (plan.cost <= case.bound):
        raise ArithmeticError("Set Cover decision disagrees with propagation")
    return dict(n=n, sets=[sorted(s) for s in sets], k=k, positive=positive, rules=rules,
                size=case.size, copies=case.copies, vertices=len(case.graph.nodes),
                bound=case.bound, cost=plan.cost, direct=plan.direct, relaxation=plan.relaxation,
                cuts=plan.branches, within=truth)

# The four roles of DEMANDS have exactly one possible partner each.
RULES = (("none", "none", False), ("none", "none", True), ("sole", "none", False),
         ("one", "none", False), ("union", "none", False), ("none", "head", False),
         ("none", "arrival", False), ("union", "arrival", True), ("sole", "head", True))
ALL = (1 << len(RULES)) - 1
MEET = sum(1 << i for i, (_, _, m) in enumerate(RULES) if m)
UNION = sum(1 << i for i, (g, _, _) in enumerate(RULES) if g in ("one", "union"))
SOLE = sum(1 << i for i, (g, _, _) in enumerate(RULES) if g == "sole")
ARRIVE = sum(1 << i for i, (_, r, _) in enumerate(RULES) if r == "arrival")
HEAD = sum(1 << i for i, (_, r, _) in enumerate(RULES) if r == "head")


def _options(root, edges):
    """Literal pending queues and masks. No ranked thresholds or solver calls."""
    queue, discovered = [root], {root}
    seen = heads = solo = 0
    options = []

    def remember():
        nonlocal heads, solo
        if queue and queue[0] != root:
            heads |= 1 << queue[0]
        if len(queue) == 1:
            solo |= 1 << queue[0]
        pending = sum(1 << v for v in queue)
        options.append((len(options), seen, pending, heads, solo))

    remember()
    while queue:
        for w in edges.get(queue[0], ()):
            seen |= 1 << w
            if w not in discovered:
                queue.append(w)
                discovered.add(w)
            remember()
        queue.pop(0)
        remember()
    return options


def _foreign(current, other, root, goal):
    result = 0
    closed = other[1] | root
    if not other[2] and not closed & goal and not current[2] & ~closed:
        result |= UNION
        if current[4] & closed:
            result |= SOLE
    if other[1] & goal and current[1] & root:
        result |= ARRIVE
        if current[3] & root:
            result |= HEAD
    return result


def _proof(f, g, r, t, s, d, other_f, other_r):
    if not f[2] or not r[2] or f[1] & d or r[1] & s:
        return ALL
    meet = MEET if f[1] & r[1] else 0
    return meet | _foreign(f, g, other_f, d) | _foreign(r, t, other_r, s)


def brute(graph, inverse):
    forward, reverse = graph.orient(inverse)
    roles = [_options(0, forward), _options(1, forward), _options(1, reverse), _options(2, reverse)]
    best = [[sum(map(len, roles))]*len(RULES) for _ in range(2)]
    count = 0
    for f, g, r, t in product(*roles):
        count += 1
        cost = f[0] + g[0] + r[0] + t[0]
        if cost >= best[1][0]:
            continue
        # Arguments after the states are singleton bit masks for IDs 0,1,2.
        common = (_proof(f, g, r, t, 1, 2, 2, 4)
                  & _proof(f, g, t, r, 1, 4, 2, 2)
                  & _proof(g, f, t, r, 2, 4, 1, 2))
        if not common:
            continue
        for plus, possible in enumerate((common, common & _proof(g, f, r, t, 2, 2, 1, 4))):
            while possible:
                bit = possible & -possible
                i = bit.bit_length()-1
                if cost < best[plus][i]:
                    best[plus][i] = cost
                possible -= bit
    return best, count


def exhaustive():
    arcs = list(product(range(3), repeat=2))
    cases = vectors = maximum = improves = 0
    for mask in range(1 << len(arcs)):
        graph = Graph(range(3), [e for i, e in enumerate(arcs) if mask >> i & 1])
        for inverse in (False, True):
            solutions, n = brute(graph, inverse)
            vectors += n
            for plus in (False, True):
                for rule, optimum in zip(RULES, solutions[plus], strict=True):
                    guard, relay, meet = rule
                    plan = exact(graph, DEMANDS, plus, inverse, guard=guard, relay=relay, meeting=meet)
                    if plan.cost != optimum:
                        raise ArithmeticError((mask, inverse, plus, rule, optimum, plan))
                    cases += 1
                    maximum = max(maximum, plan.branches)
                    improves += plan.cost < plan.direct
    return dict(cases=cases, vectors=vectors, max_cuts=maximum, improvements=improves, discrepancies=0)


def families():
    negative = [
        reduced(1, [{0}], 1),
        reduced(2, [{0, 1}], 1),
        reduced(2, [{0}, {1}], 1),
        reduced(2, [{0}, {1}], 2),
    ]
    cycle = [{0, 1}, {1, 2}, {0, 2}]
    positive = [reduced(3, cycle, k, positive=True, guard="none", relay=r, meeting=m)
                for k, r, m in product((1, 2), ("head", "arrival"), (False, True))]
    scaling = []
    for n in (4, 8, 16, 32):
        case = positive_cover(n, [set(range(n))], 1)
        for relay in ("head", "arrival"):
            plan = exact(case.graph, case.demands, True, False, guard="none", relay=relay, meeting=True)
            scaling.append(dict(n=n, relay=relay, cost=plan.cost, direct=plan.direct,
                                relaxation=plan.relaxation, cuts=plan.branches))
    return dict(negative=negative, positive=positive, scaling=scaling)


if __name__ == "__main__":
    print(json.dumps(dict(exhaustive=exhaustive(), **families()), indent=2, sort_keys=True))
