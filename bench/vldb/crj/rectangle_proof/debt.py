"""Finite paid-prefix model. Independent of BFS, the matching pilot and the flow solver."""

from collections import Counter
from functools import cache
from itertools import combinations_with_replacement, product
import json


def rules(end):
    """h[x] is the first accepted right depth. Either end always suffices."""
    return tuple(
        tuple(reversed(row)) + (0,)
        for row in combinations_with_replacement(range(end + 1), end)
    )


def settle(rule, a, b):
    while b < rule[a]:
        a, b = a + 1, b + 1
    return a, b


def distance(x, y):
    return sum(abs(a - b) for a, b in zip(x, y, strict=True))


def contraction():
    out = Counter()
    points = tuple(product(range(5), repeat=2))
    for rule in rules(4):
        result = {x: settle(rule, *x) for x in points}
        for x, y in product(points, repeat=2):
            drop = distance(x, y) - distance(result[x], result[y])
            if drop < 0 or drop % 2:
                raise ArithmeticError((rule, x, y))
            out[drop] += 1
    return dict(rules=len(rules(4)), pairs=sum(out.values()), distance_drop=dict(out))


CELLS = ((0, 2), (0, 3), (1, 2), (1, 3))
ZERO = (0, 0, 0, 0)


def step(point, cell):
    a, b = CELLS[cell]
    return tuple(x + (i in (a, b)) for i, x in enumerate(point))


def enabled(grid, point, cell):
    a, b = CELLS[cell]
    return point[b] < grid[cell][point[a]]


def prefix(grid):
    trace = [ZERO]
    for cell in range(4):
        now = trace[-1]
        while enabled(grid, now, cell):
            now = step(now, cell)
        trace.append(now)
    return trace


def covered(old, point):
    """Only inspect the ordinary trace up to the purchased frontier."""
    return all(a <= b for a, b in zip(old, point, strict=True))


def matching(grid, point):
    left, right, bottom, diagonal = [enabled(grid, point, i) for i in range(4)]
    if (left and diagonal) or (right and bottom):
        return 2
    return int(left or right or bottom or diagonal)


def experiment(grid, opening):
    """An independent fully paid component costs opening events and is now inert."""
    trace = prefix(grid)
    regular = sum(trace[-1])
    out = Counter()
    todo = [(ZERO, 0, 0, opening // 4, 0)]
    seen = set()

    @cache
    def remaining(state):
        return matching(grid, state)

    while todo:
        point, k, debt, room, inserted = state = todo.pop()
        if state in seen:
            continue
        seen.add(state)
        old = trace[k]
        if distance(point, old) > debt:
            raise ArithmeticError("understated debt")
        if k == 4:
            paid = sum(point)
            difference = abs(paid - regular)
            if difference > min(debt, paid, regular) or 5 * difference > opening + min(
                paid, regular
            ):
                raise ArithmeticError((grid, opening, state, regular))
            out["terminal"] += 1
            if inserted * 4 > opening:
                out["beyond_fixed"] += 1
                out[
                    "increase"
                    if paid > regular
                    else "decrease"
                    if paid < regular
                    else "tie"
                ] += 1
            continue
        if covered(old, point):
            debt = sum(point) - sum(old)
            lower = opening + min(
                sum(point) + remaining(point), sum(old) + remaining(old)
            )
            room = max(room, lower // 5)
        now = point
        while enabled(grid, now, k):
            now = step(now, k)
        todo.append((now, k + 1, debt, room, inserted))
        if debt + 2 <= room:
            for i in range(k, 4):
                if enabled(grid, point, i):
                    todo.append((step(point, i), k, debt + 2, room, inserted + 2))
    out["states"] = len(seen)
    return out


def panel():
    summary = {}
    for opening in (4, 6, 8, 16):
        total = Counter()
        for grid in product(rules(2), repeat=4):
            total.update(experiment(grid, opening))
        summary[opening] = dict(total)
    return dict(contraction=contraction(), grids=len(rules(2)) ** 4, sweeps=summary)


if __name__ == "__main__":
    print(json.dumps(panel(), indent=2, sort_keys=True))
