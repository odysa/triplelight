"""Deterministic stress constructors for the mathematical model only."""

from itertools import product
from cycle import Ring


def complete(sizes):
    sides = [[(part,k) for k in range(n)] for part, n in enumerate(sizes)]
    return Ring({edge: 1 for i in range(4) for edge in product(sides[i-1], sides[i])})


def hub(n):
    arcs = {}
    for j in range(n):
        vs = [(0,0), (1,j), (2,j), (3,j)]
        for i in range(4):
            arcs[vs[i-1], vs[i]] = 1
    return Ring(arcs)


def obstruction(d):
    """All edges lie on cycles. The cheap orientation is cyclic on the core."""
    k = d*d
    arcs = complete([d]*4).arcs
    charge = dict.fromkeys(arcs, d)
    for i in range(4):
        relay = ((i+2) % 4, d)
        for j in range(d):
            u = (i,j)
            v = ((i+1) % 4,j)
            arcs[v,relay] = 1
            charge[v,relay] = d+k
            for t in range(k):
                leaf = ((i-1) % 4, d+1+j*k+t)
                arcs[relay,leaf] = arcs[leaf,u] = 1
                charge[leaf,u] = 1
    return Ring(arcs), charge


def formula(d):
    """Work counts, independent of any timer."""
    return dict(d=d, support=8*d**3+4*d*d+4*d, cycles=5*d**4,
                psi=16*d**3+8*d*d, optimum=12*d**3+4*d*d,
                every_priority_at_least=d*d*(d+d*d))


def ramp(k, n):
    """Strict local choices become asymptotically twice as expensive as a part order."""
    if k < 8 or k % 4 or n < 1:
        raise ValueError("ring size")
    cursor = [0]*4

    def add(i):
        j = i % 4
        cursor[j] += 1
        return (j, cursor[j]-1)

    layers = [[add(i) for _ in range(n+i)] for i in range(k)]
    arcs = {}
    for i, layer in enumerate(layers):
        next_layer = layers[(i+1) % k]
        relay, tail = add(i+2), add(i+3)
        arcs[relay,tail] = 1
        for u in layer:
            arcs[tail,u] = 1
            for v in next_layer:
                arcs[u,v] = 1
        for v in next_layer:
            arcs[v,relay] = 1
    return Ring(arcs)
