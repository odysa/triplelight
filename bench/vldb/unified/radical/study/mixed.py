"""All 4×4 grids and all subsets of vertical reflex chords."""

import json
from collections import Counter
from itertools import combinations

from bounds import corners, exact_solver, segments, transpose


def chords(columns, size):
    out = []
    for x, (a, b) in enumerate(zip(columns, columns[1:]), 1):
        diff = a ^ b
        for i, j in segments(a & b, size):
            if i and diff >> (i - 1) & 1 and diff >> j & 1:
                out.append((x, i, j))
    return out


def conflict(v, h):
    x, y1, y2 = v
    y, x1, x2 = h
    return x1 <= x <= x2 and y1 <= y <= y2


def barred(rows, width, chords):
    prior = set()
    result = 0
    for i, row in enumerate(rows):
        bars = sorted(x for x, a, b in chords if a <= i < b)
        active = set()
        for start, stop in segments(row, width):
            marks = [start] + [x for x in bars if start < x < stop] + [stop]
            active.update(zip(marks, marks[1:]))
        result += len(active - prior)
        prior = active
    return result


def kinds(mask, size):
    occupied = {divmod(i, size) for i in range(size * size) if mask >> i & 1}

    def count(cells, diagonal):
        rest = set(cells)
        n = 0
        while rest:
            n += 1
            todo = [rest.pop()]
            while todo:
                a, b = todo.pop()
                for x, y in [(a - 1, b), (a, b - 1), (a, b + 1), (a + 1, b)] + (
                    [(a - 1, b - 1), (a - 1, b + 1), (a + 1, b - 1), (a + 1, b + 1)]
                    if diagonal
                    else []
                ):
                    if (x, y) in rest:
                        rest.remove((x, y))
                        todo.append((x, y))
        return n

    blank = {
        (x, y) for x in range(-1, size + 1) for y in range(-1, size + 1)
    } - occupied
    contact = any(
        ({(x, y), (x + 1, y + 1)} <= occupied and {(x + 1, y), (x, y + 1)} <= blank)
        or ({(x + 1, y), (x, y + 1)} <= occupied and {(x, y), (x + 1, y + 1)} <= blank)
        for x in range(size - 1)
        for y in range(size - 1)
    )
    return dict(
        disconnected=count(occupied, False) > 1,
        hole=count(blank, True) > 1,
        corner=contact,
    )


def trial(n):
    solve = exact_solver(n, n)
    info = Counter()
    witnesses = {}
    for mask in range(1 << (n * n)):
        cols = [(mask >> (x * n)) & ((1 << n) - 1) for x in range(n)]
        rows = transpose(cols, n)
        lhs, rhs = chords(cols, n), chords(rows, n)
        chi, _, reflex = corners(cols, n)
        best = 10**9
        for k in range(len(lhs) + 1):
            for chosen in combinations(lhs, k):
                count = barred(rows, n, chosen)
                keep = sum(all(not conflict(v, h) for v in chosen) for h in rhs)
                assert count == chi + reflex - k - keep, (mask, chosen, keep, count)
                best = min(best, count)
                info["subsets"] += 1
        goal = solve(mask)
        assert best == goal
        labels = kinds(mask, n)
        labels["any"] = True
        labels["mixed_strict"] = best < chi + reflex - max(len(lhs), len(rhs))
        labels["crossing"] = any(
            conflict(v, h) and h[1] < v[0] < h[2] and v[1] < h[0] < v[2]
            for v in lhs
            for h in rhs
        )
        labels["shared_endpoint"] = any(
            conflict(v, h) and v[0] in h[1:] and h[0] in v[1:] for v in lhs for h in rhs
        )
        for name, yes in labels.items():
            if yes:
                info[name] += 1
                witnesses.setdefault(
                    name,
                    dict(
                        mask=mask,
                        optimum=goal,
                        vertical=chi + reflex - len(lhs),
                        horizontal=chi + reflex - len(rhs),
                    ),
                )
    return dict(size=n, counts=info, witnesses=witnesses)


if __name__ == "__main__":
    print(json.dumps(trial(4), indent=2))
