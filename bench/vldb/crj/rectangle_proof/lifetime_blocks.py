"""Exact strip orders on a sparse square support with two omitted corners."""


def peak(n, g, c, d):
    if g < 1 or n < 2*g or min(c, d) < 1:
        raise ValueError("need disjoint positive corner widths and positive prices")
    if n == 2*g:
        if g == 1:
            return 2*c+d, "rows"
        return min(((g+1)*c+(g-1)*d, "rows"), ((2*g-1)*c+d, "small"))
    if d <= c:
        return (n+1)*c+(n-g-1+int(g == 1))*d, "rows"
    first = ((2*n-g-1)*c+(g+1)*d, "front")
    if g == 1:
        return first
    return min(first, ((n+g-1)*c+(n-2*g+1)*d, "tail"))


def _turns(n, g, rule):
    if rule == "rows":
        yield from ((0, i) for i in range(n))
    if rule == "small":
        for shift in (0, g):
            for j in range(g):
                yield 1, (j+g-shift) % n
                yield 0, j+shift
    if rule == "front":
        for j in range(g):
            yield 1, j
        for i in range(n-2*g):
            yield 1, i+g
            yield 0, i
        for j in range(n-g, n):
            yield 1, j
    if rule == "tail":
        for i in range(n-2*g+1):
            yield 0, i
        yield 1, n-g
        for j in range(n-g+1, n):
            yield 0, j-g
            yield 1, j
        for j in range(g):
            yield 1, j
            yield 0, n-g+j


def order(n, g, rule, partners):
    """Read a sorted strip at most twice. Tail opens a few row prefixes first."""
    latest = [-1]*n
    for s, v in _turns(n, g, rule):
        if rule == "tail" and s == 1 and v == n-g:
            for i in range(n-2*g+1, n-g):
                for j in partners(0, i):
                    if j >= n-g:
                        break
                    latest[i] = j
                    yield i, j
        for other in partners(s, v):
            i, j = (other, v) if s else (v, other)
            if latest[i] < j:
                latest[i] = j
                yield i, j


def frame(n, g):
    """A sufficient support with at most 7n-2g positions before overlaps."""
    lines = {0, n-g, n-1}

    def entries(axis, v):
        if v in lines:
            for k in range(n):
                if max(k, v) >= g and min(k, v) < n-g:
                    yield k
            return
        required = set(lines)
        required.add((v-g if axis else v+g) % n)
        if v == g or v == n-g-1:
            for k in range(n):
                if max(k, v) < g or min(k, v) >= n-g:
                    continue
                if k in required or (v == g and k < g) or (v == n-g-1 and k >= n-g):
                    yield k
            return
        if v < g:
            required.add(g)
        if v >= n-g:
            required.add(n-g-1)
        for k in sorted(required):
            if max(k, v) >= g and min(k, v) < n-g:
                yield k

    return entries
