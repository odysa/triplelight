"""Witness orders with arbitrary hidden placements of unpriced events."""


def order(g, high, *, mode):
    """A complete order. Indices in high transport a paid ticket across the first cut."""
    n, late, outer, inner = 4*g, 3*g, 3*g-1, 2*g-1
    for i in range(g, n):
        yield i, 0
    for j in range(1, g):
        yield g, j
        if mode == "wide" and j < g-1:
            yield (outer if j in high else late), j
    for j in range(g, late):
        yield 0, j
    for j in range(1, g-1):
        if j in high:
            yield g+j, 2*g+j
            yield late, 2*g+j
    yield inner, outer
    yield late, outer

    for j in range(1, g):
        yield late+j, j
        if j < g-1:
            yield n-1, j
            yield late+j, outer
    for i in range(1, g):
        yield i, g
    yield n-1, g
    for j in range(late, n):
        yield 0, j

    for i in range(1, inner):
        if i-g not in high:
            yield i, i+g
            if mode != "plain" and i > g:
                yield outer, i+g
        yield n-1, i+g
        yield i, n-1
    yield n-1, outer
    yield inner, n-1
    for i in range(inner+1, outer):
        yield i, i+g
        yield outer, i+g
        yield i, n-1
    yield outer, n-1


def support(g, high, *, mode):
    cells = set()
    for i in range(4*g):
        first = 0 if i >= g else g
        last = 4*g-1 if i < 3*g else 3*g-1
        cells.update(((i, first), (first, i), (i, last), (last, i),
                      (i, (i+g) % (4*g))))
    for j in range(1, g-1):
        if j in high:
            cells.add((3*g, 2*g+j))
            if mode == "wide":
                cells.add((3*g-1, j))
        elif mode != "plain":
            if mode == "wide":
                cells.add((3*g, j))
            cells.add((3*g-1, 2*g+j))
    return cells
