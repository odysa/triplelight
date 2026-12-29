"""Independent checks of the unpaid-cap reduction. No solver or source imports."""
from collections import Counter, deque
from fractions import Fraction as Q
from itertools import combinations, product
from math import ceil, comb, floor


def plus(*vectors):
    return tuple(map(sum, zip(*vectors, strict=True)))


def costs(h):
    return tuple(sum(n * min(k, i) for i, n in enumerate(h, 1)) for k in range(1, 5))


def hist(c):
    slopes = [y - x for x, y in zip((0,) + c, c)]
    return tuple(x - y for x, y in zip(slopes, slopes[1:] + [0]))


def design(c, p, q, weights, d=0):
    # Obtain right sides from proposed jumps, not their supplied histograms.
    paid = [(14*c, 18*c), (32*c, 32*c)] if not d else [(14*c*d, 32*c*d//(d-1))]
    F = [(8, a+2, 2, r+1) for a, r in paid]
    F += [(8+p*n, 2, 2+(p+2*q)*n, 1) for n in weights]
    diffs = [(a, 0, 0, -r) for a, r in paid] + [(0, p*n, -q*n, 0) for n in weights]
    h, N = len(F), sum(weights)
    A, R = map(sum, zip(*paid))
    L = max(4*h+p*N//2, h+(A+q*N)//2, h+(R+p*N)//2, h+q*N)
    L += (h-L) % 2
    padding = (2*L-8*h-p*N, 2*L-2*h-A-q*N, 2*L-2*h-R-p*N, L-h-q*N)
    assert all(x >= 0 and x % 2 == 0 for x in padding)
    F[0] = plus(F[0], padding)
    sides = [(f, hist(plus(costs(f), jump))) for f, jump in zip(F, diffs, strict=True)]
    assert sides[0][1] == plus((8+2*paid[0][0], 2, paid[0][1]+2, 1), padding)
    for n, (_, reverse) in zip(weights, sides[len(paid):], strict=True):
        assert reverse == (8, 2+(2*p+q)*n, 2, 1+q*n)
    for pair in sides:
        for side in pair:
            assert side[0] >= 8 and min(side) > 0 and [x % 2 for x in side] == [0, 0, 0, 1]
    o = plus(*(costs(f) for f, _ in sides))
    b = (7*L, 12*L, 15*L, 16*L)
    assert o == plus(b, (0, 0, q*N, R))
    assert plus(o, *diffs) == plus(b, (A, p*N, 0, 0))
    target = (7*(L+2*c), 12*(L+2*c), 15*(L+2*c), 16*(L+2*c))
    assert target == plus(b, (14*c, 24*c, 30*c, 32*c))
    count = 7*L + A//2 + 3*h - 2
    B = 32*L+R
    assert count == sum((sum(t)+1)//2 for pair in sides for t in pair) + 2*h - 2
    assert B == sum(costs(t)[-1] for pair in sides for t in pair)
    return sides, b, target, count, B


def graph(sides, implications):
    adj = [[], []]
    def vertex():
        adj[0].append([])
        adj[1].append([])
        return len(adj[0])-1
    def link(i, j, orientation):
        assert i != j and j not in adj[0][i] and j not in adj[1][i]
        adj[orientation][i].append(j)
        adj[1-orientation][j].append(i)
    def segment(length, endpoint, role):
        for _ in range(length):
            src = vertex()
            link(src, endpoint, role)
            endpoint = src
        return endpoint
    roots = []
    for pair in sides:
        for role, (a, b, c, e) in enumerate(pair):
            quad = segment((e-1)//2, vertex(), role)
            three = segment(c//2, quad, role)
            two = segment(b//2, three, role)
            roots.extend(segment(n, v, role) for n, v in
                         [((a-6)//2, two), (1, two), (1, three), (1, quad)])
    stems = []
    for role in (0, 1):
        leaves = roots[role*4::8]
        while len(leaves) > 1:
            parent = vertex()
            link(parent, leaves.pop(), role)
            link(parent, leaves.pop(), role)
            leaves.insert(0, parent)
        stems.append(leaves[0])
    link(*stems, 0)
    n = len(adj[0])
    assert sum(map(len, adj[0])) == n-1
    assert max(len(x)+len(y) for x, y in zip(*adj, strict=True)) == 3
    queue, seen = [0], {0}
    for v in queue:
        for z in adj[0][v]+adj[1][v]:
            if z not in seen:
                seen.add(z)
                queue.append(z)
    assert len(seen) == n
    owners, visited = {}, set()
    for ix, pair in enumerate(sides):
        for role, h in enumerate(pair):
            start = ix*8+role*4
            zone, block = set(), {}
            for i in range(start, start+4):
                queue = [roots[i]]
                for v in queue:
                    zone.add(v)
                    queue.extend(adj[role][v])
                    for j in range(len(adj[role][v])+1):
                        block.setdefault((role, v, j), []).append(i)
            assert visited.isdisjoint(zone)
            visited.update(zone)
            assert Counter(map(len, block.values())) == Counter(dict(enumerate(h, 1)))
            owners.update(block)
    demands = {(8*i+x, 8*i+4+y) for i in range(len(sides)) for x, y in product(range(4), repeat=2)}
    demands.update((8*i, 8*j+4) for i, j in implications)
    assert len(demands) == 16*len(sides)+len(implications)
    return n, len(roots), Counter(map(tuple, owners.values())), demands


def flow(graph, w):
    _, r, owners, requests = graph
    source, sink = r, r+1
    arcs = [{} for _ in range(r+2)]
    def link(u, v, amount):
        arcs[u][v] = arcs[u].get(v, 0)+amount
        arcs[v].setdefault(u, 0)
    hard = sum(w)*sum(len(mask)*n for mask, n in owners.items())+1
    for i, j in requests:
        link(i, j, hard)
    for mask, n in owners.items():
        for k, price in enumerate(w, 1):
            if not price:
                continue
            aux = len(arcs)
            arcs.append({})
            if mask[0] % 8 < 4:
                link(source, aux, n*k*price)
                for i in mask:
                    link(aux, i, n*price)
            else:
                link(aux, sink, n*k*price)
                for i in mask:
                    link(i, aux, n*price)
    def reach(root):
        parent, queue = {root: None}, deque([root])
        while queue:
            i = queue.popleft()
            for j, val in arcs[i].items():
                if val > 0 and j not in parent:
                    parent[j] = i
                    queue.append(j)
        return parent
    value = 0
    while sink in (paths := reach(source)):
        path, v = [], sink
        while v != source:
            path.append((paths[v], v))
            v = paths[v]
        delta = min(arcs[i][j] for i, j in path)
        value += delta
        for i, j in path:
            arcs[i][j] -= delta
            arcs[j][i] += delta
    assert sink not in paths
    desc = [set(reach(i)) for i in range(r)]
    fixed = [1 if i in paths else 0 if sink in desc[i] else None for i in range(r)]
    return value, fixed, desc


def replay(d):
    if d:
        spec = design(3, 96, 240, [1], 2)
        rules = []
        prices = [(16, 7, [None, None])]
    else:
        spec = design(1, 8, 10, [1]*4)
        rules = [(3, 2), (4, 2), (5, 2), (5, 3), (5, 4)]
        prices = [(1, 1, [1, None]), (8, 7, [1, 0]), (9, 7, [None, 0])]
    sides, b, target, vertices, B = spec
    data = graph(sides, rules)
    assert data[0] == vertices and sum(len(a)*b for a, b in data[2].items()) == B
    for k in range(4):
        unit = [int(i == k) for i in range(4)]
        assert flow(data, unit)[0] == b[k]
    for u, e, paid in prices:
        value, fixed, reach = flow(data, (u, 0, 0, e))
        assert value == u*target[0]+e*target[-1]
        state = paid+[None]*(len(sides)-len(paid))
        assert fixed == [x for x in state for _ in range(8)]
        free = [i for i, x in enumerate(fixed) if x is None]
        for i, j in product(free, repeat=2):
            assert (j in reach[i]) == (i//8 == j//8 or (i//8, j//8) in rules)
    print('flow', 'interior' if d else 'endpoint', 'vertices', vertices, 'roots', data[1],
          'demands', len(data[3]), 'B', B, 'floors', b, 'tested prices', len(prices)+4)


def reduction(v, edges, k, d):
    # For a chosen vertex subset every number of eligible edges from zero
    # through the induced edge count occurs. Avoid enumerating arc assignments.
    m = len(edges)
    b0 = max(m, comb(k, 2))+1
    t, W = k*b0+comb(k, 2), v*b0+m
    z = (t-3*W) % d
    a, b = 3*W-2*t+z, 2*W+z
    P = a+b+W
    assert min(a, b) > 0 and P % (2*d) == 0
    original = set()
    clique = False
    for mask in range(1 << v):
        size = mask.bit_count()
        induced = sum(mask & edge == edge for edge in edges)
        if size == k and induced == comb(k, 2):
            clique = True
        original.update(range(size*b0, size*b0+induced+1))
    inside = {x+y for x in original for y in (0, a, a+b)}
    H = d*P
    draw = {0} | {H+x for x in inside}
    N, T = H+P, P+P//(2*d)
    assert max(draw) == N and (P//2 in inside) == clique and H+2*b0+1 in draw and H+2*b0 in draw
    K = 2*d+1
    X, Y = K*T+1, K*(N-T)+1
    p, q, c = 24*K*Y, 30*K*X, X*Y
    weights = [b0]*v + [1]*m + [a, b, H]
    assert sum(weights) == N and 24*c-p*T == 24*Y and 30*c-q*(N-T) == 30*X
    have, good = 1, []
    for j in range(1, 2*d+1):
        next_set = 0
        for w in draw:
            next_set |= have << w
        have = next_set
        if (have >> (j*T)) & 1:
            good.append(j)
    assert good == ([d, 2*d] if clique else [2*d])
    if d > 1:
        # Any two-plan interior optimum has masses 1/d and (d-1)/d.
        assert any(d*T-(d-1)*x in draw for x in draw) == clique
        assert H+H+P == 2*d*T
    return clique, (v, m, k, d), (c, p, q, weights)


def check_linear():
    for m in range(3, 251):
        p, q = 48*(m-1), 60*(m+1)
        _, b, target, _, B = design(m, p, q, [1], 2)
        assert B == 32*(60*m+62)+64*m
        lo = 1-Q(target[2]-b[2], q)
        hi = Q(target[1]-b[1], p)
        assert 2*lo < 1+Q(1, m) < 2*hi
        assert next(j for j in range(2, 2*m+1, 2) if ceil(j*lo) <= floor(j*hi)) == 2*(m-1)
    print('linear amplification m=3..250')


def check_transfer():
    cache = set()
    tests = Counter()
    for v, ds in [(4, (1, 2, 3, 4, 7, 13)), (5, (1, 2, 3))]:
        masks = [2**i + 2**j for i, j in combinations(range(v), 2)]
        for bits in range(1, 1 << len(masks)):
            edges = [x for i, x in enumerate(masks) if bits & 2**i]
            for d, k in product(ds, range(3, v)):
                yes, key, (c, p, q, weights) = reduction(v, edges, k, d)
                tests[v, yes] += 1
                if key in cache:
                    continue
                cache.add(key)
                design(c, p, q, weights)
                if d > 1:
                    design(c*(d-1), p*(d-1), q*(d-1), weights, d)
    print('transfer yes/no by v', sorted(tests.items()), 'total', sum(tests.values()))
    print('distinct size templates', len(cache))


if __name__ == '__main__':
    if not __debug__:
        raise RuntimeError("Use assertions")
    replay(0)
    replay(2)
    check_linear()
    check_transfer()
