"""Synthetic falsification checks for static whole-list determination."""
from collections import Counter
from itertools import combinations, product


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def fillings(r, c, cells):
    """Enumerate active arcs with fixed margins and cell counts.

    The fixed saturated padding is implicit. It contributes constants to
    the answer and to every observed list, so it cannot affect collisions.
    """
    target = {(i, j): r.count(i) * c.count(j) // 2 for i, j in cells}
    row_choices = []
    for a in r:
        possible = [y for y, b in enumerate(c) if (a, b) in cells]
        row_choices.append(list(combinations(possible, len(possible) // 2)))
    degrees = [sum((a, b) in cells for a in r) // 2 for b in c]
    for rows in product(*row_choices):
        arcs = [(x, y) for x, cols in enumerate(rows) for y in cols]
        if Counter((r[x], c[y]) for x, y in arcs) != target:
            continue
        seen = Counter(y for x, y in arcs)
        if all(seen[y] == d for y, d in enumerate(degrees)):
            yield arcs


def condition(mask, r, c, cells, a, b):
    def groups(offset, classes, colors):
        return {key: {colors[x] for x, group in enumerate(classes)
                      if key == group and not (mask >> (offset+x)) & 1}
                for key in set(classes)}

    def direction(left, right, active):
        return all(len(values) <= 1 or
                   len({v for g, h in active if g == key for v in right[h]}) <= 1
                   for key, values in left.items())

    left = groups(0, r, a)
    right = groups(len(r), c, b)
    return (direction(left, right, cells) and
            direction(right, left, [(j, i) for i, j in cells]))


def all_purchases(r, c, cells, a, b):
    data = []
    for arcs in fillings(r, c, cells):
        matrix = sum(1 << (x*len(c)+y) for x, y in arcs)
        value = sum(a[x]*b[y] for x, y in arcs)
        data.append((matrix, value))
    require(data and len({v for m, v in data}) > 1, "nontrivial example")
    masks = 1 << (len(r)+len(c))
    valid = 0
    for mask in range(masks):
        visible = sum(1 << (x*len(c)+y) for x in range(len(r)) for y in range(len(c))
                      if mask & ((1 << x) | (1 << (len(r)+y))))
        answers = {}
        success = all(answers.setdefault(m & visible, v) == v for m, v in data)
        require(success == condition(mask, r, c, cells, a, b), "criterion")
        valid += int(success)
    return len(data), masks, valid


def incidence(n, edges):
    """Construct all degree-class sizes and the exact padded table."""
    m = len(edges)
    p = [2*(m+i+1) for i in range(1, n+1)]
    u = [3*x for x in p]
    v = [2*(j+1) for j in range(1, m+1)] + [8*x for x in p]
    adj = list(edges) + [(i,) for i in range(n)]
    T = m*(m+1)//2
    D = 1 + T + sum(u) + sum(v)
    d = [D+i for i in range(1, n+1)]
    e = [D+j for j in range(1, m+n+1)]
    pad_c = [d[i] - sum(v[j]//2 for j, ends in enumerate(adj) if i in ends) for i in range(n)]
    pad_r = [e[j] - sum(u[i]//2 for i in ends) for j, ends in enumerate(adj)]
    sizes_r, sizes_c = u + pad_r, v + pad_c
    deg_r, deg_c = d + v, e + u
    H = {(i, j): u[i]*v[j]//2 for j, ends in enumerate(adj) for i in ends}
    H.update({(i, m+n+i): u[i]*pad_c[i] for i in range(n)})
    H.update({(n+j, j): v[j]*pad_r[j] for j in range(n+m)})
    require(min(sizes_r+sizes_c) > 0, "positive padding")
    for sizes, degrees in ((sizes_r, deg_r), (sizes_c, deg_c)):
        require(len(degrees) == len(set(degrees)) == len(sizes), "degree collision")
    mass_r, mass_c = Counter(), Counter()
    for (i, j), count in H.items():
        cap = sizes_r[i] * sizes_c[j]
        if count != cap:
            require(count*2 == cap and min(sizes_r[i], sizes_c[j]) >= 4 and
                    sizes_r[i] % 2 == sizes_c[j] % 2 == 0, "unbalanced active cell")
        mass_r[i] += count
        mass_c[j] += count
    require([mass_r[i] for i in range(len(deg_r))] == [x*y for x,y in zip(sizes_r, deg_r)], "row mass")
    require([mass_c[j] for j in range(len(deg_c))] == [x*y for x,y in zip(sizes_c, deg_c)], "column mass")
    return p, d, e, adj, D, T


def purchases(instance, units):
    """Optimize over all canonical row states, including empty and mixed.

    For fixed rows, each column class seeing at least two colors must
    give up its minority. Doing just this suffices simultaneously, since
    every such class can retain 1 as its sole color around mixed rows.
    """
    p, d, e, adj, D, T = instance
    m = len(adj) - len(p)
    if units:
        d, e = [1]*len(d), [1]*len(e)
    options = []
    for i, x in enumerate(p):
        choices = [(0, 3*x*d[i])]
        if i < 3:
            choices.append((1 << i, 0))
        else:
            choices += [(1 << k, 2*x*d[i]) for k in range(3)] + [(7, 0)]
        options.append(choices)
    best = None
    for trial in product(*options):
        colors, costs = zip(*trial)
        cost = sum(costs)
        for j, ends in enumerate(adj):
            visible = 0
            for i in ends:
                visible |= colors[i]
            if visible.bit_count() > 1:
                cost += e[j] * (1 if j < m else 4*p[j-m])
        if best is None or cost < best:
            best = cost
    B = sum(2*p[i]*d[i] for i in range(3, len(p)))
    if units:
        return best - B
    quotient, remainder = divmod(best - B, D)
    require(0 <= remainder <= T, "perturbation")
    return quotient


def cut(n, edges):
    """Enumerate edge deletions and test component separation."""
    for k in range(len(edges)+1):
        for gone in combinations(range(len(edges)), k):
            group = list(range(n))
            for j, (x, y) in enumerate(edges):
                if j not in gone:
                    u, v = group[x], group[y]
                    group = [u if label == v else label for label in group]
            if len(set(group[:3])) == 3:
                return k
    raise ValueError("no separating deletion")


def graphs():
    possible = list(combinations(range(4), 2))
    for mask in range(1 << len(possible)):
        yield 4, [e for j, e in enumerate(possible) if mask & (1 << j)]
    yield 5, [(0, 3), (1, 3), (2, 4), (3, 4), (0, 4)]
    yield 5, list(combinations(range(5), 2))
    yield 5, [(0, 3), (0, 3), (1, 4), (1, 4), (2, 4), (3, 4)]


def main():
    a, b = [1, 2, 1, 3], [1, 2, 1, 2]
    one, two = [0]*4, [0, 0, 1, 1]
    print("Single 4 by 4 cell (fillings, masks, valid)", all_purchases(one, one, {(0, 0)}, a, b))
    # A small analogue with half-full 2 by 2 cells and active degrees 2, 1.
    cells = {(0, 0), (0, 1), (1, 0)}
    print("Three cells (fillings, masks, valid)", all_purchases(two, two, cells, a, b))
    colors = [1, 1, 2, 2]
    print("Cross-column only", all_purchases(two, two, cells, a, colors))
    print("Cross-row only", all_purchases(two, two, cells, colors, b))
    count = 0
    for n, edges in graphs():
        target = cut(n, edges)
        instance = incidence(n, edges)
        require(purchases(instance, False) == purchases(instance, True) == target, "cut recovery")
        count += 1
    print(count, "terminal-cut instances matched in both price models")


if __name__ == "__main__":
    main()
