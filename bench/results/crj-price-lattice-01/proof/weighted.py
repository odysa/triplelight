"""Additional arithmetic tests on genuine rooted instances and parameterized families."""

from fractions import Fraction
from itertools import combinations, count, product
from math import gcd, lcm

from chain import basis, require, solve, subtract


def rooted_trade(groups, implications, background=None):
    """All pairs are unreachable. Each block has two equal-price choices."""
    fresh = count()
    edges, queries, left, right = [], [], [], []

    def tail(steps):
        root = v = next(fresh)
        for _ in range(steps):
            u = next(fresh)
            edges.append((v, u))
            v = u
        return root, v

    def star(size, length):
        hub, _ = tail((length - 1)//2)
        sources = [next(fresh) for _ in range(size)]
        edges.extend((s, hub) for s in sources)
        return sources

    for size, common, private in groups:
        forward = star(size, common)
        reverse = [tail((length-1)//2)[1] for length in private]
        queries.extend(product(forward, reverse))
        left.append(forward[0])
        right.append(reverse[0])
    queries.extend((left[i], right[j]) for i, j in implications)
    if background:
        unique, events = background
        gap = events - unique
        require(gap >= 2 and gap % 2 == 0 and unique >= gap+8, "background range")
        forced = star(2, gap-1) + star(2, 1)
        forced.extend(next(fresh) for _ in range(unique - gap - 8))
        end = tail((events+1)//2)[1]
        queries.extend((s, end) for s in forced)
    return edges, queries


def index(rows):
    return gcd(*(abs(a*d-b*c) for (a, b, _), (c, d, _) in combinations(rows, 2)))


def check_periods(rng, rooted, width, verify):
    stronger = 0
    for _ in range(80):
        n = rng.randint(2, 6)
        sizes = [2, 3] + [rng.randint(2, 6) for _ in range(n-2)]
        groups = []
        for size in sizes:
            common = rng.choice((3, 9, 15))
            private = 2*size + common*(size+3)//3
            groups.append((size, common, [private] if private % 2 else [1, private-1]))
        implications = [(i, j) for i, j in combinations(range(n), 2) if not rng.randrange(4)]
        net = rooted(*rooted_trade(groups, implications))
        caps = (1, 2, width(net))
        face, affine = solve(net, tuple((k, 1) for k in caps), verify)
        vectors = []
        for choices in product((0, 1), repeat=n):
            if all(choices[j] <= choices[i] for i, j in implications):
                vectors.append(tuple(sum(2*m+s*min(m, k) if b else sum(p)
                                         for (m,s,p), b in zip(groups, choices, strict=True))
                                     for k in caps))
        expected = {subtract(v, affine.origin) for v in vectors}
        require(affine.origin in vectors and basis(expected) == basis(affine.steps), "rank two basis")
        require(len(face.requires) == n, "unexpected extra component")
        old = index(expected)
        require(old > 0, "missing rank")
        for _ in range(4):
            d = rng.randint(2, 10)
            target = tuple(Fraction(sum(col), d) for col in zip(*rng.choices(vectors, k=d), strict=True))
            q = lcm(*(t.denominator for t in target))
            extra = tuple(int(q*t) for t in subtract(target, affine.origin))
            period = q*old//index(expected | {extra})
            require(period == affine.period(target) and d % period == 0, "determinantal divisor")
            stronger += int(period > q)
    return dict(rank_two_games=80, targets=320, stronger=stronger)


def parameters(groups, t):
    w = sum(groups)
    weights = [*groups, 4*w, 3*w]
    d, x, y = 8*w, 4*w+t, 4*w-t
    m, r = 2*d+1, 5*d+3*len(weights)
    return weights, x, m, (y*m+d-r, x*m-r)


def schedule_bound(groups, t, choices):
    """Check all caps up to saturation for a distribution of priced switches."""
    weights, x, m, (u, e) = parameters(groups, t)
    require(e-u >= 2 and e-u+8 <= u, "bad padding")
    require(sum(w*q for w,q in zip(weights, choices, strict=True)) == x, "wrong active target")
    for k in range(1, 2*max(weights)+2):
        floor = expected = u if k == 1 else e
        for a, q in zip(weights, choices, strict=True):
            f = 4*a+2+min(k, 2*a+1)
            r = 5*a+3
            floor += min(f, r)
            expected += r + (f-r)*q
        require(m*expected <= (m+1)*floor, "unpriced cap violation")
        if k in (1, 2*max(weights)+1):
            require(m*expected == (m+1)*floor, "untight endpoint")


def check_witness(rooted, width, verify, closed, costs):
    # The same rooted construction has both yes and no instances with period one.
    actual = []
    for implications in ([(0, 1)], [(1, 0)]):
        groups, t = [2, 4], 2
        weights, x, m, background = parameters(groups, t)
        blocks = [(2*a+1, 1, [1]*(a//2) + [3]*(2*a+1-a//2)) for a in weights]
        net = rooted(*rooted_trade(blocks, implications, background))
        caps = (1, width(net))
        face, affine = solve(net, tuple((k, 1) for k in caps), verify)
        wanted = ((sum(weights)-x)*(m+1), x*(m+1))
        require(affine.period(wanted) == 1, "period must pass")
        rows = {costs(net.streams, face.lengths(net, mask), caps) for mask in closed(face)}
        require(min(v[0] for v in rows) == wanted[0]*m//(m+1), "wrong rooted U")
        require(min(v[1] for v in rows) == wanted[1]*m//(m+1), "wrong rooted E")
        actual.append(wanted in rows)
    require(actual == [True, False], "wrong pure optima")

    edges = list(combinations(range(4), 2))
    yes = examined = 0
    for mask in range(1, 64):
        selected = [edge for j, edge in enumerate(edges) if mask >> j & 1]
        scale = 1 + max(len(selected), 3)
        groups = [2*scale]*4 + [2]*len(selected)
        t = 2*(3*scale+3)
        schedule_bound(groups, t, [Fraction(t, sum(groups))]*len(groups) + [1, 0])
        found = False
        for picks in product((0, 1), repeat=len(groups)):
            if not all(picks[4+i] <= picks[v] for i,pair in enumerate(selected) for v in pair):
                continue
            examined += 1
            if sum(w*q for w,q in zip(groups, picks, strict=True)) == t:
                schedule_bound(groups, t, [*picks, 1, 0])
                found = True
        triangle = any(all(e in selected for e in combinations(triple, 2))
                       for triple in combinations(range(4), 3))
        require(found == triangle, "wrong one-draw decision")
        yes += int(found)
    return dict(rooted_period_one=actual, formulas=63, feasible_choices=examined, one_draw=yes)
