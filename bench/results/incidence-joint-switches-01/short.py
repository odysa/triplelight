"""Small independent binary realization and short-expression checks."""
from collections import Counter, defaultdict
from itertools import combinations
import sys


def check(flag):
    if not flag:
        raise AssertionError


def circuits(arcs, transpose):
    # A balanced directed multigraph splits into closed trails.
    while arcs:
        root = here = arcs[-1][0]
        while True:
            k = next(k for k, arc in enumerate(arcs) if arc[0] == here)
            _, there, label = arcs.pop(k)
            if here != root and prev != label:
                t = ((here, prev), (root, label), (here, label), (root, prev))
                yield tuple((j, i) for i, j in t) if transpose else t
            if there == root:
                break
            prev, here = label, there


def trades(a, b, r, c):
    blocks = defaultdict(lambda: ([], []))
    for sign, d in enumerate((a-b, b-a)):
        for i, j in sorted(d):
            blocks[r[i], c[j]][sign].append((i, j))
    rows, cols = defaultdict(list), defaultdict(list)
    for (g, h), (plus, minus) in blocks.items():
        for (i, j), (u, v) in zip(plus, minus, strict=True):
            if i != u:
                rows[g].append((u, i, j))
            if j != v:
                cols[h].append((v, j, u))
    for t, axis in enumerate((rows, cols)):
        for arcs in axis.values():
            yield from circuits(arcs, t)


def certify(a, b, r, c, known):
    out = Counter()
    d = a ^ b
    cases = list(trades(a, b, r, c))
    check(len(cases) <= len(d) - 2)
    for t in cases:
        check(frozenset(t) in known)
        for i, j in t:
            check((r[i], c[j]) in {(r[x], c[y]) for x, y in d})
        out.update(t[:2])
        out.subtract(t[2:])
    target = Counter(a)
    target.subtract(b)
    check(out == target)
    return len(cases)


def families(n, m, fine):
    positions = [(i, j) for i in range(n) for j in range(m)]
    data = defaultdict(list)
    for mask in range(1 << len(positions)):
        a = frozenset(x for bit, x in enumerate(positions) if mask >> bit & 1)
        dr, dc = Counter(i for i, j in a), Counter(j for i, j in a)
        r = tuple((dr[i], i % fine) for i in range(n))
        c = tuple((dc[j], j % fine) for j in range(m))
        key = r, c, tuple(sorted((r[i], c[j]) for i, j in a))
        data[key].append(a)
    return data


def exhaustive(n, m, fine):
    counts = Counter()
    for (r, c, _), aa in families(n, m, fine).items():
        if len(aa) < 2:
            continue
        # Only actual binary pairs in this original fiber certify a move.
        known = {a ^ b for a, b in combinations(aa, 2) if len(a ^ b) == 4}
        for a, b in combinations(aa, 2):
            counts['pairs'] += 1
            counts['trades'] += certify(a, b, r, c, known)
    print((n, m, fine), dict(counts))


def tight(k):
    base = range(k)
    active = [(g, t) for g in base for t in base]
    labels = active + [(k+p, t) for p in base for t in base]
    pad = {(i, j) for i, (g, _) in enumerate(labels)
           for j, (h, _) in enumerate(labels)
           if (g < k <= h <= g+k) or (h < k <= g <= h+k)}
    a, b = [{(g*k+(h+t)%k, h*k+(g+t)%k) for g in base for h in base} | pad
            for t in (0, 1)]
    degrees = [1+k*(g+1) if g < k else k*(2*k-g) for g, _ in labels]
    for x in (a, b):
        check(Counter(i for i, j in x) == Counter(j for i, j in x) ==
              Counter(dict(enumerate(degrees))))
    check(len(set(degrees)) == 2*k)
    def score(i, j):
        (g, t), (h, s) = labels[i], labels[j]
        return int(t <= h) + int(s <= g)
    delta = sum(score(*x) for x in a) - sum(score(*x) for x in b)
    check(delta == 2*k*(k-1))
    known = set()
    for g in base:
        for i, u in combinations(range(g*k, (g+1)*k), 2):
            for j, v in combinations(range(k*k), 2):
                if j//k == v//k:
                    continue
                box = [(i,j), (u,v), (i,v), (u,j)]
                for oriented in (box, [(y,x) for x,y in box]):
                    known.add(frozenset(oriented))
                    check(abs(sum(score(x,y)*sign for (x,y),sign in
                                  zip(oriented, (1,1,-1,-1)))) <= 1)
    check(certify(a, b, degrees, degrees, known) == delta)
    print('k', k, 'changed', len(a^b), 'minimum', delta)


if __name__ == '__main__':
    if len(sys.argv) > 1:
        exhaustive(*map(int, sys.argv[1:]))
    else:
        for size in [2, 3, 4, 5]:
            tight(size)
