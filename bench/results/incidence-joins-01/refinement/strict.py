"""Connected strict-choice family with two opposite high-degree rings."""

from collections import Counter


def stress(k, n, width):
    if k < 8 or k % 4 or n < 2 or width <= n+k:
        raise ValueError("expected k >= 8 divisible by four, n >= 2 and width > n+k")
    keys = Counter()
    rows = []

    def vertex(part):
        p = part % 4
        keys[p] += 1
        return p, keys[p]

    def link(x, y):
        if y[0] != (x[0]+1) % 4:
            raise ValueError("typed ring")
        rows.append([x[0], x[1], y[1]])

    layers = [[vertex(i) for _ in range(n+i)] for i in range(k)]
    attach = []
    for i, layer in enumerate(layers):
        other = layers[(i+1) % k]
        p, q = vertex(i+2), vertex(i+3)
        link(p, q)
        if i < 4:
            attach.append(p)
        for u in layer:
            link(q, u)
            for v in other:
                link(u, v)
        for v in other:
            link(v, p)

    # p_i is a vertex of the *wide* part, with two new neighbors.
    for p, other in zip(attach[:2], attach[2:], strict=True):
        i = p[0]
        before, after = vertex(i-1), vertex(i+1)
        link(before, p)
        link(p, after)
        for _ in range(width-1):
            u = vertex(i)
            link(before, u)
            link(u, after)
        link(after, other)
        link(other, before)
        for _ in range(width-1):
            v = vertex(i+2)
            link(after, v)
            link(v, before)
    return sorted(rows)


def mixed(rows):
    """Choose even sources on the original layers and both narrow hub parts as sources."""
    sizes = Counter()
    for part, x, _ in rows:
        sizes[part, x] += 1
    # For (k,n,M), only narrow hub nodes have out-degree M. Their neighbors
    # are in the wide parts. All other edges keep the common odd-head choice.
    width = max(sizes.values())
    return [int((part % 2 == 1 and sizes[part,x] == width) or
                (part % 2 == 0 and sizes[(part+1) % 4,y] == width))
            for part,x,y in rows]
