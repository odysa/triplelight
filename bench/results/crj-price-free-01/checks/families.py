"""Exact checks of linear amplification and the transfer from weighted choices."""

from fractions import Fraction as Q
from itertools import combinations, product
from math import ceil, comb, floor
from pathlib import Path
import json
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check import add, audit, curve, require


def realize(paid, weights, p, q):
    """Build path-length histograms. Large graph instances stay symbolic."""
    blocks = []
    for a, r in paid:
        blocks.append(((8, a+2, 2, r+1), (8+2*a, 2, r+2, 1)))
    for n in weights:
        blocks.append(((8+p*n, 2, 2+(p+2*q)*n, 1), (8, 2+(2*p+q)*n, 2, 1+q*n)))
    count = len(blocks)
    total = sum(weights)
    a, r = map(sum, zip(*paid))
    size = max(4*count+p*total//2, count+(a+q*total)//2,
               count+(r+p*total)//2, count+q*total)
    size += (count-size) % 2
    wanted = 2*size, 2*size-q*total, 2*size+2*q*total-r, size+r-q*total
    initial = add(*(f for f, _ in blocks))
    pad = tuple(u-v for u, v in zip(wanted, initial))
    require(all(t >= 0 and t % 2 == 0 for t in pad), pad)
    blocks[0] = tuple(add(h, pad) for h in blocks[0])
    for pair in blocks:
        for h in pair:
            require(h[0] >= 8 and min(h) > 0 and [n % 2 for n in h] == [0, 0, 0, 1], h)
    sides = [(curve(f), curve(g)) for f, g in blocks]
    switches = [tuple(b-a for a, b in zip(x, y)) for x, y in sides]
    require(switches == [(u, 0, 0, -v) for u, v in paid] +
            [(0, p*n, -q*n, 0) for n in weights], switches)
    origin = add(*(x for x, y in sides))
    b = add(*(tuple(map(min, zip(x, y))) for x, y in sides))
    require(b == tuple(size*k for k in (7, 12, 15, 16)), b)
    require(origin == add(b, (0, 0, q*total, r)), origin)
    return blocks, b, size


def certificate(scale, weights, p, q, interior=0):
    if interior:
        require(interior >= 2 and scale % (interior-1) == 0, "bad interior")
        paid = [(14*scale*interior, 32*scale*interior//(interior-1))]
        w = (16, 7*(interior-1))
        x = (Q(1, interior),)
    else:
        paid = [(14*scale, 18*scale), (32*scale, 32*scale)]
        w = (1, 1)
        x = (Q(1), Q(0))
    blocks, b, size = realize(paid, weights, p, q)
    sides = [(curve(f), curve(g)) for f, g in blocks]
    value = lambda c: w[0]*c[0]+w[1]*c[3]
    minimum = sum(min(map(value, pair)) for pair in sides)
    ratio = Q(minimum, value(b))
    require(ratio == 1+Q(2*scale, size), ratio)
    require(all((ratio*c).denominator == 1 for c in b), "noninteger cap budget")
    require(sum(value(f) != value(g) for f, g in sides) == len(paid)-1, "paid tie count")
    require(sum(a*z for (a, r), z in zip(paid, x)) == 14*scale, "U equality")
    require(sum(r*(1-z) for (a, r), z in zip(paid, x)) == 32*scale, "E equality")
    lo, hi = sum(weights)-Q(30*scale, q), Q(24*scale, p)
    return blocks, b, ratio, size, lo, hi


def growth():
    first = None
    for m in range(3, 101):
        blocks, b, ratio, size, lo, hi = certificate(m, [1], 48*(m-1), 60*(m+1), 2)
        require(size == 60*m+62, size)
        require((lo, hi) == (Q(1, 2)+Q(1, 2*(m+1)), Q(1, 2)+Q(1, 2*(m-1))), (lo, hi))
        witness = Q(m+1, 2*m)
        require(lo < witness < hi, witness)
        possible = [j for j in range(2, 2*m+1, 2) if ceil(lo*j) <= floor(hi*j)]
        require(min(possible) == 2*(m-1), possible)
        if m == 3:
            first = audit(blocks, 2, (1, 2*witness), b, ratio, (16, 7))
    return first


def choices(edges, d):
    v, k = 4, 3
    b = 1 + max(len(edges), comb(k, 2))
    w, t = b*v + len(edges), b*k + comb(k, 2)
    c = (t-3*w) % d
    inner = [b]*v + [1]*len(edges) + [3*w-2*t+c, 2*w+c]
    p = sum(inner)
    require(p % (2*d) == 0, "fractional target")
    gate = d*p
    weights = inner + [gate]
    arcs = [(v+i, z) for i, edge in enumerate(edges) for z in edge]
    arcs.append((len(inner)-1, len(inner)-2))
    arcs.extend((i, len(inner)) for i in range(len(inner)))
    closed = {}
    for assignment in product((0, 1), repeat=len(weights)):
        if all(assignment[a] <= assignment[b] for a, b in arcs):
            closed[assignment] = sum(u*z for u, z in zip(weights, assignment))
    require(any(z[v] == 0 and z[:v]+(1,)+z[v+1:] in closed for z in closed), "unit step")
    target = p + p//(2*d)
    return weights, set(closed.values()), target


def reduction(edges, d, interior):
    clique = any(set(combinations(nodes, 2)) <= set(edges) for nodes in combinations(range(4), 3))
    weights, attainable, target = choices(edges, d)
    n = sum(weights)
    k = 2*d+1
    x, y = k*target+1, k*(n-target)+1
    scale = x*y*max(1, interior-1)
    p, q = 24*scale*k//x, 30*scale*k//y
    _, b, ratio, _, lo, hi = certificate(scale, weights, p, q, interior)
    require((lo, hi) == (target-Q(1, k), target+Q(1, k)), "band")
    require(b[1]+p*target < ratio*b[1] and b[2]+q*(n-target) < ratio*b[2], "dual slack")
    reachable, good = {0}, []
    for j in range(1, 2*d+1):
        reachable = {a+b for a in reachable for b in attainable}
        require(ceil(j*lo) == floor(j*hi) == j*target, "unpaid gap")
        if j*target in reachable and (not interior or j % interior == 0):
            good.append(j)
    require(good == ([d, 2*d] if clique else [2*d]), (edges, d, good))
    return clique


def main():
    all_edges = tuple(combinations(range(4), 2))
    stats = {}
    for d in (1, 2, 3, 4):
        for interior in ((0,) if d == 1 else (0, d)):
            outcomes = [reduction(edges, d, interior) for n in range(1, 7)
                        for edges in combinations(all_edges, n)]
            stats[f"{'interior' if interior else 'endpoint'}_D{d}"] = dict(
                yes=outcomes.count(True), no=outcomes.count(False))
    print(json.dumps(dict(linear_gap_m3=growth(), growth_parameters=98, reductions=stats),
                     sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
