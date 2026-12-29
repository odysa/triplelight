"""Check path examples by exact elimination, then exercise uniform and exceptional guards."""

from collections import Counter
from fractions import Fraction as Q
from itertools import combinations, product
from math import factorial, gcd, lcm
from pathlib import Path
import json


def check(ok, label):
    if not ok:
        raise ArithmeticError(label)


def solve(columns, rhs):
    rows = [list(map(Q, row)) for row in zip(*columns, rhs, strict=True)]
    for j in range(len(rows)):
        k = next(i for i in range(j, len(rows)) if rows[i][j])
        rows[j], rows[k] = rows[k], rows[j]
        rows[j] = [x / rows[j][j] for x in rows[j]]
        for i, row in enumerate(rows):
            if i != j and row[j]:
                rows[i] = [a - row[j] * b for a, b in zip(row, rows[j], strict=True)]
    return tuple(row[-1] for row in rows)


def rank(rows):
    """Integer row operations suffice for testing membership in a rational hyperplane."""
    rows = list(rows)
    pivots = 0
    for j in range(len(rows[0])):
        k = next((i for i in range(pivots, len(rows)) if rows[i][j]), None)
        if k is None:
            continue
        rows[pivots], rows[k] = rows[k], rows[pivots]
        pivot = rows[pivots]
        for i in range(pivots + 1, len(rows)):
            row = rows[i]
            if row[j]:
                rows[i] = [pivot[j]*x - row[j]*y for x, y in zip(row, pivot, strict=True)]
        pivots += 1
    return pivots


def support(p, slots):
    """Any smaller independent corner set extends to an independent m-tuple."""
    m = len(p)
    point = (*[int(x*slots) for x in p], slots)
    for corners in combinations(product((0, 1), repeat=m), m):
        rows = [(*corner, 1) for corner in corners]
        if rank(rows) == m:
            check(rank([*rows, point]) == m+1, "smaller affine hull")


def parameters(d):
    a, current = [], 0
    for power in range(d-1, -1, -1):
        current += (4*d+1) * (4*d)**power
        a.append(current)
    m = d-1
    total = sum(a)
    k = m*(2*total+1)
    offsets = [*range(2, m+1), m*m+1]
    z = [d*x - sum(a[:-1]) for x in a[:-1]]
    check(Q(total, z[-1]) - m >= Q(85, 144), "interior slack")
    return a, k, total, offsets, z


def paths(d, t):
    """Generate the nested lengths directly by alternating finite sums."""
    if d == 2:
        check(t % 26 == 25, "two-cap scale")
        return [((33*t-8, 27*t+6), (27*t-8, 15*t+6)), ((41, 21), (35, 3))]
    check(t >= 4*d*d and t % 2 == 0, "higher-dimensional scale")
    m = d-1
    a, _, total, offsets, _ = parameters(d)
    blocks = []
    for i, offset in enumerate(offsets):
        h = 2*(t+offset)*total
        pairs = []
        for j, length in enumerate(a):
            common = (2*total+1)*(t+1)*(length - (a[j-1] if j else 0)) - 6*(i == j == 0)
            current = (j < m) + (i == j)
            previous = 1 + (i == j-1) if j else 0
            pairs.append((common + d*h*(j == m), common + h*(current-previous)))
        blocks.append(tuple(tuple(sum((-1)**k * pairs[j+k][(side+k) % 2] for k in range(d-j))
                                  for j in range(d)) for side in (0, 1)))
    return blocks


def side(d, full, tail):
    """Price nested owners by counting cells of each multiplicity."""
    hist = Counter()
    for lengths in (full, tail):
        for j, value in enumerate(lengths):
            check(value >= 3 and value % 2 == 1, "odd length")
            step = value - (lengths[j+1] if j+1 < len(lengths) else 0)
            check(step > 0, "nested length")
            hist[j+1] += step
    return tuple(sum(n * min(k, j) for j, n in hist.items()) for k in range(1, d+1))


def game(d, t, j):
    check(0 <= j <= t+1, "guard range")
    layout = paths(d, t) + [((3+2*j,), (2*t+7,)), ((3,), (5,))]
    origin, floors, trades = [0]*d, [0]*d, []
    budget = vertices = requests = 0
    for x, y in layout:
        f, r = side(d, x, y[1:]), side(d, y, x[1:])
        check(sum(f) <= sum(r), "cheapest side")
        if sum(f) == sum(r):
            trades.append([b-a for a, b in zip(f, r, strict=True)])
        for i in range(d):
            origin[i] += f[i]
            floors[i] += min(f[i], r[i])
        budget += f[-1] + r[-1]
        vertices += sum((length+1)//2 for length in (*x[:2], *y[:2]))
        requests += len(x) + len(y) - 1
    check(len(trades) == d-1, "tied trades")
    *p, v = solve([*trades, [-b for b in floors]], [-x for x in origin])
    check(v == Q(sum(origin), sum(floors)) and all(0 < x < 1 for x in p), "mean")
    slots = lcm(*(x.denominator for x in p))
    q = lcm(*((x*v).denominator for x in floors))
    check(slots % q == 0 and (j or q == 1), "grid")
    check(2*factorial(d)*slots <= budget**d, "slot bound")
    check(d*factorial(d)*slots <= q*budget**(d-1), "positive normal bound")
    result = dict(B=budget, vertices=vertices, requests=requests, floors=floors,
                  q=q, slots=slots, value=str(v), threshold_support=len(set(p))+1)
    return p, result


def physical_block(d):
    """Use short lengths to check the four-copy matching itself, independently of scale."""
    x = tuple(2*j+1 for j in range(d, 0, -1))
    y = tuple(4*j+1 for j in range(d, 0, -1))
    n = 2*d-1
    a, b = list(range(1, d)), list(range(d, n))
    components = [(x, [0, *a]), (x[1:], [i+n for i in a]),
                  (y[1:], b), (y, [n, *(i+n for i in b)])]
    adj = ([], [])
    roots = {}
    for index, (lengths, ids) in enumerate(components):
        role = index % 2
        start = len(adj[0])
        stop = start + (lengths[0]+1)//2
        for vertex in range(start, stop):
            for graph in adj:
                graph.append([])
            if vertex:
                # At each boundary the right component's orientation makes the
                # connector leave the reverse path and enter the forward path.
                adj[role][vertex-1].append(vertex)
                adj[1-role][vertex].append(vertex-1)
        for length, root in zip(lengths, ids, strict=True):
            roots[root] = (role, stop-(length+1)//2, length)
    check(set(roots) == set(range(2*n)), "toy matching")
    check(len({start for _, start, _ in roots.values()}) == 2*n, "toy seeds")

    def traverse():
        owners = {}
        visited = [set(), set()]
        for root, (role, start, length) in roots.items():
            queue = [start]
            count = 0
            for vertex in queue:
                visited[role].add(vertex)
                neighbors = adj[role][vertex]
                queue.extend(neighbors)
                for position in range(len(neighbors)+1):
                    cell = (role, vertex, position)
                    owners[cell] = owners.get(cell, 0) | (1 << root)
                    count += 1
            if count != length:
                return None
        check(visited[0].isdisjoint(visited[1]), "toy meeting")
        return Counter(owners.values())

    owners = traverse()
    check(owners is not None and max(map(int.bit_count, owners)) == d, "toy owners")
    targets = [side(d, x, y[1:]), side(d, y, x[1:])]
    equal = Counter()
    for mask in range(1 << n):
        chosen = (mask << n) | (((1 << n)-1) ^ mask)
        cost = tuple(sum(c*min(k, (h & chosen).bit_count()) for h, c in owners.items())
                     for k in range(1, d+1))
        central = mask & 1
        goal = targets[central]
        check(all(v >= w for v, w in zip(cost, goal, strict=True)), "toy mixed floor")
        equal[central] += cost == goal
    check(equal == {0: 2, 1: 2}, "two representatives per target")

    # Reverse the first connector. The terminal list of the first component changes.
    r = (x[0]+1)//2
    adj[0][r].remove(r-1)
    adj[1][r-1].remove(r)
    adj[0][r-1].append(r)
    adj[1][r].append(r-1)
    check(traverse() is None, "visible connector accepted")
    return 1 << n


def progression(d, t, j):
    u, rem = divmod(t+1, j)
    check(rem == 0 and u <= j*j <= 4*u, "interpolation window")
    if d == 2:
        check(u % 520 == 0 and 4 % gcd(117*u+4, j) == 0 and gcd(48*u+2, t) == 1,
              "two-cap exclusion")
        return
    _, k, total, offsets, z = parameters(d)
    for prime in range(3, d+2, 2):
        if any(prime % i == 0 for i in range(2, prime)):
            continue
        power = prime
        while (2*d) % power == 0:
            power *= prime
        check(u % power == 0, "odd prime requirement")
    mod = 2*max(x & -x for x in [k*total+2*d, *(k*n+2 for n in z)])
    check(j % 2 == 1 and u % mod == 1, "binary requirement")
    s = [2*(t+r) for r in offsets]
    check((2*d*mod) % gcd(k*total*u+2*d, sum(s)) == 0, "price exclusion")
    for n, x in zip(z, s, strict=True):
        check(mod % gcd(k*u*n+2, x) == 0, "switch exclusion")


def guard(d, t, j):
    a, k, total, offsets, z = parameters(d)
    constants = [k*n*(r-1) for n, r in zip(z, offsets, strict=True)]
    h = gcd(t+1, j)
    u, v = (t+1)//h, j//h
    s = [2*(t+r) for r in offsets]
    S = sum(s)
    W = k*total*u + 2*d*v
    A = [k*u*n + 2*v for n in z]
    G = [gcd(x, y) for x, y in zip(s, A, strict=True)]
    p, record = game(d, t, j)
    w = W//gcd(W, S)
    q = record["q"]
    check(w % q == 0 and w//q <= 2*k*(total-d*a[0])*d*total, "mean loss")
    for i, x in enumerate(p):
        check(x == Q(S*A[i], W*s[i]), "switch probability")
        check(Q(S, s[i]) < d-1+Q(3, 8), "margin")
        check((2*j-constants[i]) % G[i] == 0, "guard divisor")
        if 2*j == constants[i]:
            check((h*G[i]) % (t+offsets[i]) == 0, "normalized divisor")
            if d == 9 and i == 4 and t == 2*j + 4*d*d:
                check(h == 5 and 5*G[i] == 2*(t+6) and G[i] < t, "normalization control")
        estimate = w*(s[i]//G[i])
        check(estimate % x.denominator == 0 and
              estimate//x.denominator <= gcd(S, s[i])*gcd(W, A[i]), "switch loss")
        for other in range(i+1, d-1):
            pair = (2*j-constants[i])*s[other] - (2*j-constants[other])*s[i]
            check(pair > 0 and pair % (G[i]*G[other]) == 0, "pair divisibility")
    return q


def exceptions(counts):
    rare = []
    for d in range(3, 14):
        m = d-1
        _, k, total, offsets, z = parameters(d)
        t = 4*d*d
        for j in (0, 1, t//2, t, t+1):
            guard(d, t, j)
            counts["guards"] += 1
        for n, r in zip(z, offsets, strict=True):
            j = k*n*(r-1)//2
            guard(d, 2*j+t, j)
            counts["switch_exceptions"] += 1
        j, rem = divmod(k*total*(3*m-1), 4*d)
        if not rem:
            check(guard(d, 2*j, j) == 1, "integral positive guard")
            rare.append(d)
    check(rare == [12], "fixed price exception")
    first = None
    for n in (0, 1, 2, 100):
        u = 4160 + 8840*n
        j = (24*u-407)//17
        t = u*j-1
        W = 117*u+4
        check(u % 520 == 0 and u <= j <= 2*u and gcd(48*u+2, t) > 1, "bad window")
        check(47715 % gcd(W, j) == 0, "exceptional determinant")
        p, row = game(2, t, j)
        check(p == [Q(34*u*j, (u-17)*W)], "exceptional marginal")
        counts["excluded_windows"] += 1
        if not n:
            first = dict(u=u, J=j, t=t, B=row["B"], q=row["q"], slots=row["slots"])
    return dict(first_excluded=first, integral_exception=rare)


def main():
    original = json.loads(Path(__file__).with_name("path.json").read_text())
    counts = Counter()
    for key in ("witnesses", "bfs"):
        for row in original[key]:
            d, t, j = row.get("d", 2), row["t"], row["J"]
            p, fresh = game(d, t, j)
            check(all(row[k] == fresh[k] for k in fresh.keys() & row.keys()), "record")
            counts[key] += 1
            if j > 1:
                progression(d, t, j)
                counts["progressions"] += 1
            if key == "witnesses" and d <= 5:
                support(p, row["slots"])
                counts["affine_obstructions"] += 1
    for t in (25, 51, 77, 103):
        p, row = game(2, t, t-24)
        check(p == [Q(50*(t+1), 121*t+21)], "variable guard")
        check(row["q"] == row["slots"]//gcd(row["slots"], 6*t), "variable denominator")
    for d in range(2, 7):
        counts["toy_masks"] += physical_block(d)
        counts["rejected_wrong_links"] += 1
    report = exceptions(counts)
    print(json.dumps(dict(checks=counts, **report), indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
