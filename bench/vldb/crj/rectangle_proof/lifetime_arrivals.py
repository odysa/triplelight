"""One fixed ordered p graph for all adjacent-switch masks."""

from .lifetime_unpriced import support


def high_columns(bits):
    return {2*i+2-int(bit) for i, bit in enumerate(bits)}


def width(g):
    if g < 4:
        raise ValueError("at least four positions per quarter")
    return (g-2)//2


def price(g, t, c, d):
    """Peak of independent copies. c bills opening, d bills one deep extension."""
    if not (0 <= t <= width(g) and c >= 0 and d >= (g-1)*c):
        raise ValueError("outside the large extension regime")
    return min(6*g*c+(2*t+5)*d, (7*g-2)*c+(g+2)*d)


def charged(g, i, j):
    return j == (i+g) % (4*g) and not (g+1 <= i <= 2*g-2 and (i-g) % 2 == 0)


def _color(g, i):
    if i in (0, 3*g):
        return 0
    if i in (3*g-1, 4*g-1):
        return 1
    return 2 if i < 3*g else 3


def predicate(g, d):
    """Endpoint identifiers and ordered edges. Each ordinary axis follows its warm axes."""
    n = 4*g
    if d < 1:
        raise ValueError("positive extension required")
    colors = ({3, 4}, {3, 5}, {3, 6}, {4, 5}, {4, 6})
    palette = {3, 4, 5, 6}
    # IDs 1 and 2 head the ordinary lists in their respective directions.
    # 7..9 are private to the auxiliary side of the initial demands.
    left = range(10, 10+2*n)
    right = range(left.stop, left.stop+2*n)
    edges = set()
    for i in range(n):
        x, y = right.stop+2*i, right.stop+2*i+1
        j = (i+g) % n
        row_color = _color(g, i)
        col_color = row_color if charged(g, i, j) else 4
        for v in colors[row_color] | {1, x}:
            edges.add((left[n+i], v))
        for v in (palette-colors[col_color]) | {2, y}:
            edges.add((v, right[n+j]))
        for v in (7, 8, 9, x):
            edges.add((v, right[i]))
        for v in (7, 8, 9, y):
            edges.add((left[j], v))
    first = right.stop+2*n
    hub = first+2*(d-1)
    for r in range(d-1):
        edges.update(((1, first+2*r), (first+2*r+1, 2)))
    edges.update(((1, hub), (hub, 2)))
    return left, right, edges, hub+1


def factors(g, bits, d):
    """A and B use one private witness per real position in row-major order."""
    if len(bits) != width(g):
        raise ValueError("unexpected number of switches")
    left, right, edges, tag = predicate(g, d)
    n = 4*g
    cells = {(n+i, n+j) for i, j in support(g, high_columns(bits), mode="adjacent")}
    cells.update((i, n+i) for i in range(n))
    cells.update((n+i, i) for i in range(n))
    a, b = [], []
    for w, (i, j) in enumerate(sorted(cells), tag):
        a.append((left[i], w))
        b.append((w, right[j]))
    return edges, a, b


def order(g, high, *, wraps):
    """Finish a sequence of low columns, with or without opening the high band first."""
    n, late, outer, inner = 4*g, 3*g, 3*g-1, 2*g-1
    for i in range(g, n):
        yield i, 0
    if not wraps:
        for j in range(g, n):
            yield 0, j
        for j in range(1, g-1):
            if j in high:
                yield g+j, 2*g+j
                yield late, 2*g+j
        yield inner, outer
        yield late, outer
    for j in range(1, g):
        yield g, j
        yield late+j, j
        if j < g-1:
            yield n-1, j
            if not wraps:
                yield late+j, outer
    for i in range(0 if wraps else 1, g):
        yield i, g
    yield n-1, g
    if wraps:
        for j in range(g+1, n):
            yield 0, j
    for i in range(1, inner):
        if wraps or i-g not in high:
            yield i, i+g
            if i > g:
                yield late if i-g in high else outer, i+g
        yield n-1, i+g
        yield i, n-1
    if wraps:
        yield inner, outer
        for i in range(late, n-1):
            yield i, outer
    yield n-1, outer
    yield inner, n-1
    for i in range(inner+1, outer):
        yield i, i+g
        yield outer, i+g
        yield i, n-1
    yield outer, n-1


def warm(g, sequence):
    """Attach each auxiliary partner just before its first use."""
    n = 4*g
    rows, cols = set(), set()
    for i, j in sequence:
        if i not in rows:
            yield n+i, i
            rows.add(i)
        if j not in cols:
            yield j, n+j
            cols.add(j)
        yield n+i, n+j
