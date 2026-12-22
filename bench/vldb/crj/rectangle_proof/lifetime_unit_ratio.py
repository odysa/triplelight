"""Fixed-order minimax ratio when every uncertain ticket has the same price."""
from fractions import Fraction


def _costs(m, n, cells, known, unit):
    """A move destination is a vertex rank. Edges arrive in topological order."""
    objects = [(*item.corners(m, n), item.size, item.size-item.keep) for item in known]
    for i, j in cells:
        if not (0 <= i < m and 0 <= j < n):
            raise ValueError("ticket outside the product")
        objects.append((i, j, i, j, unit, unit))
    for i in range(m+1):
        for j in range(n+1):
            bought = sum(w for a, b, _, _, w, _ in objects if a < i or b < j)
            end = i*(n+1)+j
            for move, x, y in (("r", i-1, j), ("c", i, j-1)):
                if x < 0 or y < 0:
                    continue
                prior = sum(d for _, _, r, c, _, d in objects if r < x and c < y)
                group = sum(1 << k for k, (u, v) in enumerate(cells)
                            if u >= x and v >= y and (u < i or v < j))
                yield x*(n+1)+y, end, move, bought-prior, group


def _count(edges, size, chosen, limit, unit):
    best = [-1]*size
    best[0] = 0
    for start, end, _, paid, group in edges:
        if best[start] >= 0 and paid <= limit:
            new = min((group & chosen).bit_count(), (limit-paid)//unit)
            best[end] = max(best[end], best[start]+new)
    return best[-1]


def solve(m, n, cells, *, unit=1, known=()):
    """Return the sharp deterministic ratio, a release word and decision sizes."""
    cells = tuple(cells)
    if not cells or not isinstance(unit, int) or unit < 1 or min(m, n) < 1:
        raise ValueError("need a nonempty product with positive ticket fees")
    edges = list(_costs(m, n, cells, known, unit))
    size = (m+1)*(n+1)
    slots = {}
    levels = set()
    for index, (_, _, _, price, group) in enumerate(edges):
        slots.setdefault(group, []).append(index)
        for k in range(group.bit_count()+1):
            levels.add(price+unit*k)
    ratios = [Fraction(0)]*len(edges)
    tests = 0
    for limit in sorted(levels):
        if limit == 0:
            continue
        for group, indices in slots.items():
            reward = _count(edges, size, group, limit, unit)
            tests += 1
            if reward >= 0:
                for k in indices:
                    score = Fraction(edges[k][3]+reward*unit, limit)
                    ratios[k] = max(ratios[k], score)

    value = [None]*size
    value[0] = 0
    via = [None]*size
    for index, (start, end, move, _, _) in enumerate(edges):
        candidate = max(value[start], ratios[index])
        if value[end] is None or candidate < value[end]:
            value[end] = candidate
            via[end] = start, move
    node = size-1
    result = []
    while node:
        node, move = via[node]
        result.append(move)
    return value[-1], "".join(reversed(result)), dict(edges=len(edges), groups=len(slots),
                                                     levels=len(levels), decisions=tests)
