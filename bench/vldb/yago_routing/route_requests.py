"""Factor repeated two-lookup requests only when neither order can share data or a native read."""

from collections import Counter
from functools import lru_cache

from route_layout import Probe, natural, require

MAX_CALL = 256


def separate(layout, rows, *, both, call, independent=False):
    """Aggregate pair weights. Retain interactions for both permissible routing modes when archiving."""
    require(natural(call) and call <= MAX_CALL, "unsupported call price")
    first, second, together = Counter(), Counter(), Counter()

    @lru_cache(maxsize=None)
    def footprint(role, start, end):
        donors = [j for i in range(start, end) for j in layout.offers[role].get(i, ())]
        return (min(donors), max(donors) + 1) if donors else (0, 0)

    def connected(role, a, b, low, high):
        if low == high or a == b:
            return False
        if a < high and low < b:
            return True
        left, right = (b - 1, low) if b <= low else (high - 1, a)
        return layout.admits(role, left, right, call)

    for a, b, c, d, x, y, count in rows:
        fallback = (x, y) if both != "prefix" else (0, 0)
        coupled = (not independent and a < b and c < d and
                   (connected(0, a, b, *footprint(1, c, d)) or
                    (both != "prefix" and connected(1, c, d, x, y)) or
                    (both != "object" and connected(1, c, d, *footprint(0, a, b)))))
        if coupled:
            together[a, b, c, d, *fallback] += count
        else:
            if a < b:
                first[a, b, *fallback] += count
            if c < d:
                second[c, d] += count
    require(sum(first.values()) == sum(second.values()), "asymmetric demand split")
    for key, weight in sorted(together.items()):
        yield [*key, weight]
    for (a, b, x, y), count in sorted(first.items()):
        yield [a, b, 0, 0, x, y, count]
    for (c, d), count in sorted(second.items()):
        yield [0, 0, c, d, 0, 0, count]


def anchors(layout, rows, *, wildcard, call, independent=False):
    mode = "object" if wildcard else "prefix"
    for a, b, c, d, x, y, count in separate(layout, rows, both=mode, call=call, independent=independent):
        yield Probe(tuple(range(a, b)), tuple(range(c, d)), tuple(range(x, y))), count


def validate(layout, data):
    n = len(layout.lengths[0])
    rows = data["ranges"]
    require(rows and all(len(row) == 7 and all(natural(i) for i in row) for row in rows), "bad ranges")
    total = [0, 0]
    for a, b, c, d, x, y, count in rows:
        require(count > 0 and (a < b or c < d) and
                ((a == b == x == y == 0) or (a < b <= n and x < y <= n)) and
                ((c == d == 0) or c < d <= n), "bad endpoints")
        total[0] += count * (a < b)
        total[1] += count * (c < d)
    require(total[0] == total[1] == data["anchors"], "incomplete support")
    require(list(separate(layout, rows, both="union", call=MAX_CALL)) == rows, "noncanonical ranges")
