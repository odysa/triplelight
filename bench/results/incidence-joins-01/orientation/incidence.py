"""Tiny proof model. Labels and equal RDF values remain typed by occurrence."""

from collections import Counter, defaultdict
from itertools import product


def require(condition, message):
    if not condition:
        raise ValueError(message)


def fold(pairs, anchor):
    """Group equal opposite lists. Anchor 0 is the left role, 1 the right."""
    blocks = defaultdict(set)
    for edge in pairs:
        blocks[edge[anchor]].add(edge[1-anchor])
    groups = defaultdict(list)
    for a in sorted(blocks):
        groups[tuple(sorted(blocks[a]))].append(a)
    return [(tuple(values), key) if anchor == 0 else (key, tuple(values))
            for key, values in groups.items()]


def inspect(cover):
    sides = (defaultdict(list), defaultdict(list))
    for label, fields in enumerate(cover):
        require(len(fields) == 2, "rectangle")
        for side, terms in zip(sides, fields, strict=True):
            require(terms and len(set(terms)) == len(terms), "nonempty sets")
            for value in terms:
                side[value].append(label)
    require(any(all(len(v) == 1 for v in s.values()) for s in sides),
            "a single functional side per predicate is required")
    return sides


def contract(covers, pivot=None):
    """P(X,Y), Q(Y,Z), R(Z,X). Contract two safe variables, retain pivot."""
    sides = list(map(inspect, covers))
    require(len(sides) == 3, "three occurrences")
    mass = sum(len(v) for atom in sides for side in atom for v in side.values())
    axes = [(sides[i-1][1], sides[i][0]) for i in range(3)]
    active = [[t for t in lhs if t in rhs] for lhs, rhs in axes]
    raw, pairs = [], []
    for (lhs, rhs), keys in zip(axes, active, strict=True):
        raw.append(sum(len(lhs[t])+len(rhs[t]) for t in keys))
        pairs.append(sum(len(lhs[t])*len(rhs[t]) for t in keys))
    bounds = [raw[i] + sum(pairs) - pairs[i] for i in range(3)]
    if pivot is None:
        pivot = min(range(3), key=lambda i: bounds[i])
    require(pivot in (0, 1, 2) and bounds[pivot] <= mass, "unsafe forced pivot")
    arcs = Counter()
    lhs, rhs = axes[pivot]
    for t in active[pivot]:
        for a in rhs[t]:
            arcs[(0, t), (1, a)] = 1
        for c in lhs[t]:
            arcs[(3, c), (0, t)] = 1
    for side in (1, 2):
        i = (pivot + side) % 3
        lhs, rhs = axes[i]
        for term in active[i]:
            for u, v in product(lhs[term], rhs[term]):
                arcs[(side, u), (side+1, v)] += 1
    require(sum(arcs.values()) == bounds[pivot], "total edge mass")
    meta = dict(M=mass, pairs=pairs, scores=bounds, pivot=pivot)
    return dict(arcs), meta


def encode(graph):
    """Lift a unit four-part support with both neighbors at every vertex."""
    require(all(w == 1 for w in graph.values()), "unit support")
    parts = [set() for _ in range(4)]
    prev, nxt = defaultdict(set), defaultdict(set)
    for u, v in graph:
        parts[u[0]].add(u[1])
        nxt[u].add(v[1])
        prev[v].add(u[1])
    require(set(nxt) == set(prev), "two-sided support")
    require(all(sorted(keys) == list(range(len(keys))) for keys in parts), "dense ranks")
    nx, na, nb, nc = map(len, parts)
    y = {e: i for i, e in enumerate(sorted(e for e in graph if e[0][0] == 1))}
    p = [(tuple(sorted(prev[1,a])) + (nx+a,),
          tuple(sorted(y[(1,a), (2,b)] for b in nxt[1,a]))) for a in range(na)]
    q = [(tuple(sorted(y[(1,a), (2,b)] for a in prev[2,b])),
          tuple(sorted(nxt[2,b])) + (nc+b,)) for b in range(nb)]
    r = [((c,), tuple(sorted(nxt[3,c])) + (nx+na+c,)) for c in range(nc)]
    return p, q, r
