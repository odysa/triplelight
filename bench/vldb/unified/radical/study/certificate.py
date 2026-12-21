"""Independent seam lower bound and exact joint disjoint tiling DP."""

from functools import cache
from itertools import product
import json

from bounds import corners, transpose
from mixed import chords, conflict


def cost_model(n, alpha, vertical, horizontal):
    vertical_cost = {(x, y): vertical(x, y) for x in range(1, n) for y in range(n)}
    horizontal_cost = {(y, x): horizontal(y, x) for y in range(1, n) for x in range(n)}
    candidates = [[] for _ in range(n * n)]
    for x, y in product(range(n), repeat=2):
        for b in range(x + 1, n + 1):
            for d in range(y + 1, n + 1):
                bits = sum(1 << (i * n + j) for i in range(x, b) for j in range(y, d))
                boundary = []
                for i in range(x, b):
                    if y > 0:
                        boundary.append((1 << (i * n + y - 1), horizontal_cost[y, i]))
                    if d < n:
                        boundary.append((1 << (i * n + d), horizontal_cost[d, i]))
                for j in range(y, d):
                    if x > 0:
                        boundary.append((1 << ((x - 1) * n + j), vertical_cost[x, j]))
                    if b < n:
                        boundary.append((1 << (b * n + j), vertical_cost[b, j]))
                candidates[x * n + y].append((bits, boundary))

    @cache
    def solve(mask):
        if not mask:
            return 0
        first = (mask & -mask).bit_length() - 1
        return min(
            alpha + sum(w for bit, w in edges if bit & mask) + solve(mask ^ bits)
            for bits, edges in candidates[first]
            if bits & mask == bits
        )

    def certificate(mask):
        cols = [(mask >> (n * i)) & ((1 << n) - 1) for i in range(n)]
        rows = transpose(cols, n)
        chi, _, reflex = corners(cols, n)
        local = {}
        for x, y in product(range(1, n), repeat=2):

            def cell(i, j):
                return (cols[i] >> j) & 1

            a, b, c, d = cell(x - 1, y - 1), cell(x - 1, y), cell(x, y - 1), cell(x, y)
            if a + b + c + d == 3:
                v = vertical_cost[x, y - 1 if a and c else y]
                h = horizontal_cost[y, x - 1 if a and b else x]
                local[x, y] = min(v, h)
        assert reflex == len(local)
        vs, hs = chords(cols, n), chords(rows, n)
        vw = [
            max(
                0,
                alpha
                + local[x, a]
                + local[x, b]
                - sum(vertical_cost[x, y] for y in range(a, b)),
            )
            for x, a, b in vs
        ]
        hw = [
            max(
                0,
                alpha
                + local[a, y]
                + local[b, y]
                - sum(horizontal_cost[y, x] for x in range(a, b)),
            )
            for y, a, b in hs
        ]
        best = 0
        for choices in range(1 << len(vs)):
            chosen = [v for i, v in enumerate(vs) if choices >> i & 1]
            value = sum(w for i, w in enumerate(vw) if choices >> i & 1)
            value += sum(
                w for h, w in zip(hs, hw) if all(not conflict(v, h) for v in chosen)
            )
            best = max(best, value)
        return alpha * (chi + reflex) + sum(local.values()) - best

    exact = 0
    first = None
    largest = 0
    for mask in range(1 << (n * n)):
        goal = solve(mask)
        bound = certificate(mask)
        assert 0 <= bound <= goal, (mask, bound, goal)
        exact += int(bound == goal)
        if goal - bound > largest:
            first = dict(mask=mask, seam_optimum=goal, seam_bound=bound)
            largest = goal - bound
    return dict(
        alpha=alpha,
        checked=1 << (n * n),
        tight=exact,
        largest_gap=largest,
        first_largest=first,
        witness_4415=[certificate(4415), solve(4415)],
    )


def study():
    def one(_x, _y):
        return 1

    def zero(_x, _y):
        return 0

    def price(x, y):
        return (x + 2 * y) % 6

    def skew(x, y):
        return (5 * y + 3 * x + 2) % 8

    return dict(
        uniform=cost_model(4, 1, one, one),
        directional=cost_model(4, 3, price, zero),
        unequal=cost_model(4, 3, price, skew),
        only_seams=cost_model(4, 0, price, skew),
    )


if __name__ == "__main__":
    print(json.dumps(study(), indent=2))
