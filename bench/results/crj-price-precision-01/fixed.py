"""Independent graph, prefix and optimal-face checks. Uses no project inputs."""

from collections import Counter, deque
from fractions import Fraction as Q
from itertools import chain, product
from math import gcd, lcm
import json


def check(ok, *issue):
    if not ok:
        raise ArithmeticError(issue)


def add(x, y):
    return tuple(a+b for a, b in zip(x, y))


def literal(d, s, reallocate):
    """Grow four trees back from their terminal lists, then join them."""
    high = int(d > 3)
    g = [2*d+2]+[2]*(d-2)+[3]
    if high:
        g[2] = 4
    f = [2*d]+[2]*(d-2)+[3]
    f[1] = 4
    if s == 6:
        f[0], f[1], f[-1] = 2*d*d+8*d-36+2*high, 2+6*high, 17
    r, u = f.copy(), g.copy()
    r[0] += 2*s
    r[1] -= s
    r[-2] += s
    r[-1] -= s
    u[0] -= 2
    u[1] += 4
    u[2] -= 2
    adj = ([], [])

    def vertex():
        for side in adj:
            side.append([])
        return len(adj[0])-1

    def join(x, y, rev=0):
        adj[rev][x].append(y)
        adj[1-rev][y].append(x)

    def stem(end, events, rev):
        check(events >= 0 and events % 2 == 0)
        for _ in range(events//2):
            x = vertex()
            join(x, end, rev)
            end = x
        return end

    roots = []
    for number, h in enumerate((f, r, g, u)):
        rev = number % 2
        p = [h[0]-2*(d-1)]+[2]*(d-1)
        if reallocate and number == 1:
            p[0] -= 2*s
            p[1] += s
            p[-1] += s
        if reallocate and number == 3:
            p[1], p[2] = 0, 4
        base = stem(vertex(), h[-1]-1, rev)
        seeds = [None]*d
        for n in reversed(range(2, d+1)):
            seeds[n-1] = stem(base, p[n-1], rev)
            if n > 2:
                base = stem(base, h[n-2], rev)
        seeds[0] = stem(base, p[0], rev)
        roots.append(seeds)
    left, right, next_left, next_right = roots
    join(right[0], left[0])
    join(right[1], next_left[0])
    join(next_right[0], next_left[1])
    n = len(adj[0])
    check(len(set(chain.from_iterable(roots))) == 4*d)
    check(sum(map(len, adj[0])) == n-1)
    check(max(len(out)+len(inc) for out, inc in zip(*adj)) == 3)
    seen, stack = set(), [0]
    while stack:
        x = stack.pop()
        if x not in seen:
            seen.add(x)
            stack.extend(adj[0][x]+adj[1][x])
    check(len(seen) == n)
    visited, groups = set(), []
    for number, seeds in enumerate(roots):
        rev = number % 2
        area, profiles = set(), []
        for start in seeds:
            check(adj[rev][start])
            seen, todo, events = {start}, deque([start]), []
            while todo:
                x = todo.popleft()
                prior = None
                for v in sorted(adj[rev][x])+[None]:
                    events.append((rev, x, prior))
                    if v is not None and v not in seen:
                        todo.append(v)
                        seen.add(v)
                    prior = v
            check(len(set(events)) == len(events))
            area.update(seen)
            profiles.append(events)
        check(visited.isdisjoint(area))
        visited.update(area)
        groups.append(profiles)
    check(len(visited) == n)
    return n, groups


def charge(streams, d):
    counts = Counter(chain.from_iterable(streams))
    return tuple(sum(min(k, value) for value in counts.values()) for k in range(1, d+1))


def prefix_counts(f, r):
    """All length vectors on one side with the opposite side exhausted."""
    def partial(side):
        for size in product(*(range(len(row)+1) for row in side)):
            yield charge((row[:n] for row, n in zip(side, size)), len(side))
    costs = Counter()
    left, right = charge(f, len(f)), charge(r, len(r))
    for a in partial(f):
        costs[add(a, right)] += 1
    for b in partial(r):
        costs[add(left, b)] += 1
    costs[add(left, right)] -= 1
    return costs


def exposed(costs):
    floor = tuple(map(min, zip(*costs)))
    low = min(row[0]+row[-1] for row in costs)
    face = {row: count for row, count in costs.items() if row[0]+row[-1] == low}
    return floor, face


def covers(f, r, block, reallocate):
    """One endpoint per matched pair. Filter for one extra demand on the original tree."""
    d = len(f)
    chosen = Counter()
    owner_counts = []
    for side in (f, r):
        owners = {}
        for i, row in enumerate(side):
            for cell in row:
                owners[cell] = owners.get(cell, 0) | (1 << i)
        check(max(map(int.bit_count, owners.values())) == d)
        owner_counts.append(Counter(owners.values()))
    all_rows = Counter()
    for m in range(1 << d):
        c = Counter()
        for mask, owners in zip((~m, m), owner_counts):
            for group, count in owners.items():
                c[(group & mask).bit_count()] += count
        cost = tuple(sum(n*min(k, h) for h, n in c.items()) for k in range(1, d+1))
        all_rows[cost] += 1
        edge = (d-1, 0) if block == 0 else (2, 1)
        if reallocate or not (m >> edge[0]) & 1 or (m >> edge[1]) & 1:
            chosen[cost] += 1
    if not reallocate:
        check(min(x[-1] for x in all_rows) < min(x[-1] for x in chosen))
    return chosen


def mixed(corners, p, q):
    a, b, c, e = corners
    check(add(a, e) == add(b, c))
    return tuple(x+p*(y-x)+q*(z-x) for x, y, z in zip(a, b, c))


def ratio_line(corners, floor):
    """Independent minimax calculation after eliminating dominated whole-side corners."""
    good = [x for x in corners if not any(y != x and all(b <= a for a, b in zip(x, y))
                                           for y in corners)]
    check(good == corners[:2])
    start, end = good
    lines = [(Q(x, h), Q(y-x, h)) for x, y, h in zip(start, end, floor)]
    candidates = {Q(0), Q(1)}
    for (a, b), (c, e) in product(lines, repeat=2):
        if b != e and 0 <= (a-c)/(e-b) <= 1:
            candidates.add((a-c)/(e-b))
    return min((max(a+b*x for a, b in lines), x) for x in candidates)


def periods(corners, floor, value, alpha, upper, s):
    """Check exact threshold counts and the denominator spectrum on selected targets."""
    h = alpha.denominator
    gamma = h//gcd(h, 2) if s == 2 else 1
    tested = 0
    for multiplier in [*range(1, 21), 10**40+7]:
        q = multiplier*gamma
        targets = [(Q(1, 2*q), lcm(h, 2*q))]
        if q % 2 and h % 2:
            targets.append((Q(1, q), lcm(h, q)))
        for beta, size in targets:
            check(beta <= upper and size == lcm(h, beta.denominator))
            want = mixed(corners, alpha, beta)
            check(max(y/b for y, b in zip(want, floor)) == value)
            check(lcm(*(x.denominator for x in want)) == q)
            sa, sb = size*alpha, size*beta
            check(sa.denominator == sb.denominator == 1)
            counts = [size-max(sa, sb), max(sa-sb, 0), max(sb-sa, 0), min(sa, sb)]
            got = tuple(sum(c*x for c, x in zip(counts, row))/size for row in zip(*corners))
            check(got == want)
            tested += 1
    return tested


def slot_scan(corners, floor, value, s, limit=128):
    """For each size, directly test all possible pairs of marginal counts."""
    origin = corners[0]
    delta = [tuple(y-x for x, y in zip(origin, row)) for row in corners[1:3]]
    first = {}
    for size in range(1, limit+1):
        top = [int(size*h*value) for h in floor]
        for a in range(size+1):
            subtotal = [size*x+a*z for x, z in zip(origin, delta[0])]
            if subtotal[0] > top[0] or subtotal[-1] > top[-1]:
                continue
            for b in range(size+1):
                totals = [x+b*z for x, z in zip(subtotal, delta[1])]
                if all(x <= y for x, y in zip(totals, top)):
                    mean = tuple(Q(x, size) for x in totals)
                    first.setdefault(mean, size)
    periods_by_q = {}
    for mean, size in first.items():
        q = lcm(*(x.denominator for x in mean))
        periods_by_q.setdefault(q, set()).add(size)
        if s == 2:
            check(q % 17 == 0 and size == 2*q)
        else:
            n = (mean[1]-floor[1])*q
            check(n.denominator == 1)
            check(size == lcm(3, 2*q//gcd(2, int(n))))
    check(min(first.values()) == (34 if s == 2 else 3))
    if s == 2:
        check(set(periods_by_q) == set(range(17, limit//2+1, 17)))
    else:
        check(periods_by_q[1] == {3, 6})
        check(set(periods_by_q) == {q for q in range(1, limit+1)
                                    if lcm(3, q if q % 2 else 2*q) <= limit})
    return len(first)


def audit(d, s):
    high = int(d > 3)
    verified_masks = 0
    prefixes = 1
    for reallocate in (False, True):
        n, groups = literal(d, s, reallocate)
        budget = sum(len(row) for side in groups for row in side)
        expected = ((8*d+5+2*high, 4*d*d+16*d+2+12*high) if s == 2 else
                    (2*d*d+14*d-17+10*high, 8*d*d+56*d-82+40*high))
        check((n, budget) == expected)
        sides = [charge(side, d) for side in groups]
        if reallocate:
            check(sides == original)
        else:
            original = sides
        for i in (0, 1):
            f, r = groups[2*i:2*i+2]
            whole = Counter(sides[2*i:2*i+2])
            trimmed = covers(f, r, i, reallocate)
            verified_masks += sum(trimmed.values())
            check(exposed(trimmed) == exposed(whole))
            if d == 3 and not reallocate:
                complete = prefix_counts(f, r)
                check(exposed(complete) == exposed(whole))
                prefixes *= sum(complete.values())
    a, b, c, e = original
    corners = [add(a, c), add(b, c), add(a, e), add(b, e)]
    floor, face = exposed(Counter(corners))
    check(len(face) == 4)
    value, alpha = ratio_line(corners, floor)
    weighted = {Q(row[0]+row[-1], floor[0]+floor[-1]) for row in corners}
    check(weighted == {value} and alpha == Q(floor[0], floor[0]+floor[-1]))
    baseline = mixed(corners, alpha, 0)
    upper = min([Q(1)] + [(value*z-x)/(r-p) for x, z, p, r in
                          zip(baseline, floor, corners[0], corners[2]) if r > p])
    check(upper == (Q(floor[1], floor[0]+floor[-1]) if s == 2 else 1))
    if s == 6:
        check(alpha == Q(1, 3) and floor[-1] == 2*floor[0])
    targets = periods(corners, floor, value, alpha, upper, s)
    out = dict(d=d, s=s, B=budget, N=n, value=str(value), alpha=str(alpha),
               beta_limit=str(upper), targets=targets, trimmed=verified_masks)
    if d == 3:
        out.update(prefix_vectors=prefixes, floor=floor, face=corners,
                   optimal_means_up_to_128_slots=slot_scan(corners, floor, value, s))
    return out


def main():
    rows = [audit(d, s) for d in range(3, 11) for s in (2, 6)]
    print(json.dumps(dict(small=rows[:2], dimensions=[3, 10], cases=len(rows),
                          table_checks=sum(r["targets"] for r in rows),
                          trimmed_masks=sum(r["trimmed"] for r in rows)),
                     indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
