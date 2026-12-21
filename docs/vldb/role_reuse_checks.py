"""Exhaust small ordered cuts and the family separating information from records."""

from collections import Counter
from itertools import product

from bench.vldb.crj.oracle.graph import Graph
from .role_costs import require
from .role_prefixes import Mask, Projection


class Every:
    def lists(self, edges, other, tail, head, excluded, pins, reverse_lists):
        return {root: edges.get(root, ()) for root in set(tail.values())}


MODES = {"Group": Every(), "Coalesced": Mask(cells=True),
         "Cells": Mask(cells=True, continuation="global"), "Marks": Mask(continuation="global")}


def flags(values):
    return sum(1 << x for x in values)


def prefix(root, tape, tail, head, live, joint, stats):
    direct, literals = set(), set()
    least, first = {}, {}
    seen = {root}
    dead = set()
    returned = False
    result = [(0, 0, 0)]
    for _, x in tape.steps:
        if x is not None:
            a, b = tail[x], head[x]
            literals.add(x)
            direct.add(b)
            require(b in literals, "missing leader")
            stats["aliases"] += x != b
            if a not in live:
                dead.add(b)
            else:
                returned |= a == root
                seen.add(a)
                first.setdefault(a, x)
                stats["decreases"] += a in least and x < least[a]
                least[a] = min(least.get(a, x), x)
            require(direct == {v for v in literals if head[v] == v}, "direct mismatch")
            if joint:
                revealed = seen if returned else seen - {root}
                require(direct == revealed | dead, "seed or empty-key error")
        result.append((flags(literals), flags(least.values()), flags(first.values())))
    return result


def check_cuts(model, live, joint, stats):
    forward = {s: prefix(s, tape, model.source, model.target, live[0], joint, stats)
               for s, tape in model.forward.items()}
    reverse = {t: prefix(t, tape, model.target, model.source, live[1], joint, stats)
               for t, tape in model.reverse.items()}
    for f, r in product(forward.values(), reverse.values()):
        for (a, x, u), (b, y, v) in product(f, r):
            overlap = a & b
            reduced = x & y
            require((overlap & -overlap) == (reduced & -reduced), "least meeting changed")
            stats["cuts"] += 1
            stats["meeting"] += bool(overlap)
            stats["first_loses"] += bool(overlap) and not (u & v)


def check_count(model, graph, reach, inverse, stats):
    left = [(0, 1), (1, 3), (3, 4), (2, 0), (2, 2), (0, 3)]
    right = [(3, 4), (2, 2), (1, 0), (0, 5), (1, 2), (1, 1)]
    x, y = Counter(), Counter()
    for s, w in left:
        x[model.source[s]] += w
    for t, w in right:
        y[model.target[t]] += w
    for star in (False, True):
        want = free = 0
        diagonal = Counter()
        for (s, a), (t, b) in product(left, right):
            if star and s == t:
                diagonal[model.key(s, t)] += a*b
                if s in graph.nodes:
                    free += a*b
                    want += a*b
            elif ((t, s) if inverse else (s, t)) in reach:
                want += a*b
        total = free
        for (s, a), (t, b) in product(x.items(), y.items()):
            due = a*b-diagonal[s, t]
            require(due >= 0, "negative residual")
            stats["holes"] += due == 0
            if graph.known and due and t in model.forward[s].labels:
                total += due
        require(total == want, "weighted identity mismatch")
        stats["counts"] += 1


def audit():
    stats = Counter()
    pairs = list(product(range(4), repeat=2))
    for bits in range(513):
        edges = {(s, t) for s, t in product(range(3), repeat=2) if bits & (1 << (3*s+t))}
        nodes = {1} | {x for e in edges for x in e}
        graph = Graph(nodes, sorted(edges), predicate_known=bits != 512)
        reach = set(edges)
        for k in range(3):
            reach |= {(s, t) for s, t in product(range(3), repeat=2)
                      if (s, k) in reach and (k, t) in reach}
        for inverse, joint, mask in product((False, True), (False, True), MODES.values()):
            model = Projection(graph, pairs, inverse=inverse, literal=True, joint=joint,
                               mask=mask, other_predicates=[(1, 1, 1)])
            live = tuple({role[x] for x in edgeset.keys() | {1}}
                         for role, edgeset in zip((model.source, model.target), graph.orient(inverse)))
            check_cuts(model, live, joint, stats)
            check_count(model, graph, reach, inverse, stats)
    return stats


def witnesses(d, q):
    """Fixed degrees, fixed discovered classes, q independent thresholds per class."""
    s, spare = 0, 1
    cells = [[2+i*q+j for j in range(q)] for i in range(d)]
    targets = [2+d*q+i for i in range(d)]
    labels = [(x+max(targets), 1, x) for row in cells for x in row]
    domain = set(range(2+d*q+d)) | {a for a, _, _ in labels}
    controls, signatures = set(), set()
    for choices in product(range(q), repeat=d):
        rows = []
        for i, group in enumerate(cells):
            for j, x in enumerate(group):
                rows.append((s if j == choices[i] else spare, x))
                rows.append((x, targets[i]))
        graph = Graph(domain, rows)
        model = Projection(graph, [(s, u) for u in targets], other_predicates=labels, literal=True,
                           mask=Mask(continuation="global"))
        f = model.forward[model.source[s]].steps[:d+1]
        require(f[-1][1] is None, "unfinished root")
        hits = {v for _, v in f[:-1]}
        viewers = tuple(model.source[v] for _, v in f[:-1])
        degree = tuple(tuple(len(edges.get(x, ())) for x in sorted(domain))
                       for edges in graph.orient(False))
        controls.add((viewers, degree))
        thresholds = []
        for group, t in zip(cells, targets):
            arrived = [x for _, x in model.reverse[model.target[t]].steps[:q]]
            require(arrived == group, "reverse order")
            thresholds.append(next(i for i, x in enumerate(arrived) if x in hits))
        require(tuple(thresholds) == choices, "ambiguous observation")
        signatures.add(tuple(thresholds))
    require(len(controls) == 1 and len(signatures) == q**d, "lost a state")
    return len(signatures)


if __name__ == "__main__":
    print(dict(audit()))
    print(witnesses(4, 5))
