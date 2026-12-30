"""Synthetic comparison of two separator variants to all eligible rectangles."""
from itertools import combinations
from random import Random


def classes(side, basis):
    groups = {}
    for item in side:
        groups.setdefault(item[0], []).append(item)
    for group, items in groups.items():
        items.sort(key=lambda item: item[1])
        if not basis:
            continue
        # Greedy minimum-price affine basis with fraction-free elimination.
        origin = items[0]
        keep, pivots = [origin], []
        for item in items[1:]:
            z = [a-b for a,b in zip(item[2], origin[2])]
            for pos, v in pivots:
                z = [v[pos]*a-z[pos]*b for a,b in zip(z, v)]
            if any(z):
                pivots.append((next(i for i,x in enumerate(z) if x), z))
                keep.append(item)
        groups[group] = keep
    return groups


def two(items):
    best = []
    for price, label in items:
        if any(m == label and p <= price for p, m in best):
            continue
        best = [(p,m) for p,m in best if m != label] + [(price, label)]
        best.sort(key=lambda t: t[0])
        del best[2:]
    return best


def one_way(left, right, slack, delta):
    by_row = {}
    for (g,h), s in slack.items():
        if s:
            by_row.setdefault(g, []).append((h,s))
    for g, rows in left.items():
        root = rows[0]
        for other in rows[1:]:
            seen = []
            for h, s in by_row.get(g, []):
                new = two((j[1], delta(other, root, j)) for j in right[h])
                for a,x in seen:
                    for b,y in new:
                        if x != y:
                            yield root[1]+other[1]+a+b
                if s > 1 and len(new) == 2:
                    yield root[1]+other[1]+new[0][0]+new[1][0]
                seen = two(seen+new)


def compare(rows, cols, slack, f, mod, reduce):
    def delta(a,b,c):
        return tuple((x-y)%mod if mod else x-y
                     for x,y in zip(f(a,c), f(b,c)))
    def reverse(a,b,c):
        return tuple((x-y)%mod if mod else x-y
                     for x,y in zip(f(c,a), f(c,b)))
    def direct():
        for i,u in combinations(rows, 2):
            for j,v in combinations(cols, 2):
                if i[0] != u[0] and j[0] != v[0]:
                    continue
                if not slack[i[0],j[0]] or not slack[u[0],v[0]]:
                    continue
                if i[0] == u[0] and j[0] == v[0] and slack[i[0],j[0]] == 1:
                    continue
                if delta(i,u,j) != delta(i,u,v):
                    yield i[1]+u[1]+j[1]+v[1]
    r, c = classes(rows, reduce), classes(cols, reduce)
    both = [*one_way(r, c, slack, delta),
            *one_way(c, r, {(h,g):s for (g,h),s in slack.items()}, reverse)]
    if min(both, default=None) != min(direct(), default=None):
        raise AssertionError((rows, cols, slack))
    return bool(both)


def main():
    rng = Random(136)
    tally = [0, 0, 0]
    for case in range(96):
        dim = 1 + case%3
        def axis(n):
            return [(rng.randrange(n), rng.randrange(6),
                     tuple(rng.randrange(-2,3) for _ in range(dim)), i)
                    for i in range(rng.randrange(3, 9))]
        rows, cols = axis(1+case%2), axis(1+case%4)
        slack = {(r[0],c[0]):rng.randrange(3) for r in rows for c in cols}
        table = {(r[3],c[3]):(rng.randrange(6),) for r in rows for c in cols}
        def vector(r,c):
            return tuple(a*b for a,b in zip(r[2], c[2]))
        tally[0] += compare(rows, cols, slack, lambda r,c: table[r[3],c[3]], 6, False)
        tally[1] += compare(rows, cols, slack, lambda r,c: (sum(vector(r,c)),), 0, True)
        tally[2] += compare(rows, cols, slack, vector, 0, True)
    print('96 patterns, nonempty conflict families (mod 6, dot, products)', tally)


if __name__ == '__main__':
    main()
