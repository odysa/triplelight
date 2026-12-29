"""Finite checks for exact slot counts on oriented paths with matching demands."""

from collections import Counter
from fractions import Fraction as Q
from itertools import accumulate, product
from math import gcd, isqrt, lcm
import json


def check(ok, *where):
    if not ok:
        raise ArithmeticError(where)


def add(*vectors):
    return tuple(map(sum, zip(*vectors)))


def costs(lengths, d):
    """On one nested path, cap k pays the k largest selected lengths."""
    descending = sorted(lengths, reverse=True)
    return tuple(sum(descending[:k]) for k in range(1, d+1))


def invert(f, r):
    """Recover descending lengths for the two main paths."""
    x, y = [], []
    for i in reversed(range(len(f))):
        dx = f[i]-(f[i-1] if i else 0)
        dy = r[i]-(r[i-1] if i else 0)
        a, b = dx-(y[-1] if y else 0), dy-(x[-1] if x else 0)
        check(a % 2 and b % 2 and a >= 3 and b >= 3)
        check(not x or (a > x[-1] and b > y[-1]), f, r, i)
        x.append(a)
        y.append(b)
    return tuple(reversed(x)), tuple(reversed(y))


def check_block(f, r, enumerate_masks):
    d = len(f)
    x, y = invert(f, r)
    check(f == add(costs(x, d), costs(y[1:], d)))
    check(r == add(costs(y, d), costs(x[1:], d)))
    check(sum(x)+sum(y)+sum(x[1:])+sum(y[1:]) == f[-1]+r[-1])
    if not enumerate_masks:
        return 0
    # Each bit chooses a physical copy. The central pair selects x[0] or y[0].
    checked = 0
    for central in (0, 1):
        partials = []
        for i, path in enumerate((x, y)):
            pairs = []
            for assignment in product((False, True), repeat=d-1):
                main = [path[0]] if central == i else []
                extra = []
                for a, length in zip(assignment, path[1:]):
                    (main if a else extra).append(length)
                pairs.append(add(costs(main, d), costs(extra, d)))
            partials.append(pairs)
        target = (f, r)[central]
        for a, b in product(*partials):
            observed = add(a, b)
            check(all(u >= v for u, v in zip(observed, target)))
            check(sum(observed) != sum(target) or observed == target)
            checked += 1
    return checked


def setup(d):
    m = d-1
    a = tuple(accumulate((4*d+1)*(4*d)**(d-j) for j in range(1, d+1)))
    total = sum(a)
    k = m*(2*total+1)
    offsets = [*range(2, m+1), m*m+1]
    z = [d*x-sum(a[:-1]) for x in a[:-1]]
    check(len(offsets) == m and 0 < min(z) and m*max(z) < total)
    check(total % 2 and not any(h % 2 for h in z))
    return a, total, k, offsets, z


def construct(d, t, j):
    check(0 <= j <= t+1)
    if d == 2:
        check(t % 26 == 25)
        main = [((48*t-2, 75*t+4), (54*t-2, 69*t+4)), ((44, 65), (56, 59))]
        denom = 117*(t+1)+4*j
        value = 1+Q(6*(t+1), denom)
        marginals = [Q((t+1)*(48*(t+1)+2*j), t*denom)]
        floor = [x*(t+1)+2*j for x in (48, 69)]
    else:
        check(t % 2 == 0 and t >= 4*d*d)
        a, total, k, offsets, z = setup(d)
        main = []
        scales = [2*(t+h) for h in offsets]
        for i, s in enumerate(scales):
            base = [(2*total+1)*(t+1)*x-6*(i == 0) for x in a]
            f = tuple(base[p]+(p == d-1)*d*total*s for p in range(d))
            r = tuple(base[p]+((p == i)+(p < d-1))*total*s for p in range(d))
            main.append((f, r))
        denom = k*total*(t+1)+2*d*j
        value = 1+Q(d*total*sum(scales), denom)
        marginals = [Q(sum(scales)*(k*(t+1)*h+2*j), s*denom)
                     for h, s in zip(z, scales)]
        floor = [k*(t+1)*x+2*j for x in a]
    return main, value, marginals, tuple(floor)


def case(d, t, j, enumerate_masks=False):
    main, value, p, floor = construct(d, t, j)
    checked = sum(check_block(f, r, enumerate_masks) for f, r in main)
    guards = [((3+2*j,)*d, (2*t+7,)*d), ((3,)*d, (5,)*d)]
    pairs = main+guards
    budget = sum(f[-1]+r[-1] for f, r in pairs)
    if d == 2:
        check(budget == 146*t+150+2*j)
    check(floor == add(*(tuple(map(min, zip(f, r))) for f, r in pairs)))
    for i, (f, r) in enumerate(pairs):
        check((sum(f) == sum(r)) if i < d-1 else (sum(f) < sum(r)))
    check(all(0 < x < 1 for x in p))
    origin = add(*(f for f, r in pairs))
    check(value*sum(floor) == sum(origin))
    period = lcm(*(x.denominator for x in p))
    mean = tuple(value*b for b in floor)
    q = lcm(*(x.denominator for x in mean))
    check(period % q == 0 and (j != 0 or q == 1))
    stops = [int(x*period) for x in p]
    cuts = sorted(set([0, *stops, period]))
    result = (0,)*d
    for start, end in zip(cuts, cuts[1:]):
        choices = [int(x >= end) for x in stops]+[0]*len(pairs)
        corner = add(*(pair[c] for c, pair in zip(choices, pairs)))
        result = add(result, tuple((end-start)*x for x in corner))
    check(result == tuple(x*period for x in mean))
    return dict(d=d, t=t, J=j, B=budget, requests=(2*d-1)*len(main)+2, q=q,
                slots=period, value=str(value), threshold_support=len(cuts)-1,
                checked_trimmed_main_masks=checked)


def prime_powers(x, p):
    v = 1
    while x % p == 0:
        x //= p
        v *= p
    return v


def choose(d):
    """One admissible j in [sqrt(u), 2 sqrt(u)] on the specified progression."""
    if d == 2:
        u = 520
    else:
        _, total, k, offsets, z = setup(d)
        mod2 = 2*max(prime_powers(n, 2) for n in [k*total+2*d, *(k*h+2 for h in z)])
        odd = 1
        for p in range(3, d+2, 2):
            if all(p % q for q in range(2, p)):
                odd *= p*prime_powers(d, p)
        u = odd*(pow(odd, -1, mod2)+mod2*101)
        check(u % mod2 == 1)
    for j in range(isqrt(u-1)+1, isqrt(4*u)+1):
        t = u*j-1
        if d == 2:
            ok = 4 % gcd(117*u+4, j) == 0 and gcd(t, 48*u+2) == 1
        else:
            w = k*total*u+2*d
            s = [2*(t+h) for h in offsets]
            ok = (j % 2 == 1 and (d*mod2) % gcd(w, sum(s)) == 0
                  and all(mod2 % gcd(k*h*u+2, x) == 0 for h, x in zip(z, s)))
        if ok:
            return t, j
    raise ArithmeticError("No admissible finite witness")


def physical(t, j):
    """Directly construct the connected path and verify all its rooted cells."""
    main = construct(2, t, j)[0]
    paths = []
    for f, r in main:
        x, y = invert(f, r)
        paths.extend([x, x[1:], y[1:], y])
    paths.extend([(3+2*j,), (2*t+7,), (3,), (5,)])
    size = sum((lengths[0]+1)//2 for lengths in paths)
    neighbors = [[[] for _ in range(size)] for _ in range(2)]
    roots = []
    offset = 0
    for p, lengths in enumerate(paths):
        direction = p % 2
        stop = offset+(lengths[0]+1)//2
        if offset:
            neighbors[direction][offset-1].append(offset)
            neighbors[1-direction][offset].append(offset-1)
        for x in range(offset, stop-1):
            neighbors[direction][x].append(x+1)
            neighbors[1-direction][x+1].append(x)
        roots.extend((direction, offset+(lengths[0]-x)//2, x) for x in lengths)
        offset = stop
    visits = [set(), set()]
    total = 0
    owners = {}
    for index, (direction, start, expected) in enumerate(roots):
        queue = [start]
        seen = set()
        cells = set()
        while queue:
            x = queue.pop(0)
            check(x not in seen)
            seen.add(x)
            previous = None
            for nxt in sorted(neighbors[direction][x])+[None]:
                cells.add((direction, x, previous))
                if nxt is not None:
                    queue.append(nxt)
                previous = nxt
        check(len(cells) == expected, start, direction, len(cells), expected)
        for cell in cells:
            owners[cell] = owners.get(cell, 0) | (1 << index)
        visits[direction].update(seen)
        total += len(cells)
    check(visits[0].isdisjoint(visits[1]) and sum(map(len, visits)) == size)
    expected = case(2, t, j)
    check(total == expected["B"])
    grouped = Counter(owners.values())
    check(max(i.bit_count() for i in grouped) == 2)
    demands = [(i+f, i+r) for i in (0, 6) for f, r in ((0, 4), (1, 2), (3, 5))]
    demands.extend([(12, 13), (14, 15)])
    check(sorted(root for pair in demands for root in pair) == list(range(len(roots))))
    trimmed = []
    for choice in product(*demands):
        selected = sum(1 << root for root in choice)
        vector = tuple(sum(n*min(k, (group & selected).bit_count())
                           for group, n in grouped.items()) for k in (1, 2))
        trimmed.append(vector)
    floors = tuple(map(min, zip(*trimmed)))
    price = min(map(sum, trimmed))
    face = sorted({cost for cost in trimmed if sum(cost) == price})
    check(len(face) == 2)
    value = Q(price, sum(floors))
    mean = tuple(value*b for b in floors)
    p = (mean[0]-face[0][0])/(face[1][0]-face[0][0])
    check(0 < p < 1 and (1-p)*face[0][1]+p*face[1][1] == mean[1])
    q = lcm(*(c.denominator for c in mean))
    check((str(value), p.denominator, q) == (expected["value"], expected["slots"], expected["q"]))
    return dict(vertices=size, edges=size-1, roots=len(roots), B=total, t=t, J=j,
                trimmed_masks=len(trimmed), price_face=face, floors=floors, slots=p.denominator,
                q=q, value=str(value))


def main():
    rows = []
    for d in range(2, 11):
        t = 25 if d == 2 else 4*d*d
        for j in (0, 1):
            rows.append(case(d, t, j, d <= 7))
        rows.append(case(d, *choose(d), d <= 7))
    rows.extend(case(2, 77, j, True) for j in (0, 1))
    out = dict(witnesses=rows, bfs=[physical(t, j) for t in (25, 77) for j in (0, 1)],
               checked_masks=sum(x["checked_trimmed_main_masks"] for x in rows))
    print(json.dumps(out, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
