"""Independently enumerate all prefix vectors on every directed three-node graph."""
from fractions import Fraction
from itertools import product
import json

from ..oracle.graph import Graph
from .check import compare
from .model import Prices

DEMANDS = [(0, 1), (1, 2), (1, 1), (0, 2)]


def _vectors(graph, inverse, prices):
    """Literal BFS with immutable per-prefix arrival masks. No scheduler or flow code."""
    bits = {}
    allocated = 0

    def options(side, root, edges):
        nonlocal allocated
        queue = [root]
        reached = bought = 0
        out = [(0, 0, False)]
        for vertex in queue:
            row = edges.get(vertex, [])
            previous = None
            for pos, neighbor in enumerate([*row, None]):
                key = side, vertex, previous if prices.width == 1 else pos // prices.width
                if key not in bits:
                    cost = prices.cost(key)
                    bits[key] = ((1 << cost) - 1) << allocated
                    allocated += cost
                bought |= bits[key]
                # This private delivery can never be shared with any other root.
                bought |= ((1 << prices.beta) - 1) << allocated
                allocated += prices.beta
                if neighbor is not None:
                    if neighbor not in queue:
                        queue.append(neighbor)
                    reached |= 1 << neighbor
                out.append((reached, bought, False))
                previous = neighbor
        out[-1] = reached, bought, True
        return out

    forward, reverse = graph.orient(inverse)
    return (options("f", 0, forward), options("f", 1, forward),
            options("r", 1, reverse), options("r", 2, reverse))


def brute(graph, inverse, prices):
    """One visit per vector. Test both closures and both witness rules literally."""
    fs, gs, rs, ts = _vectors(graph, inverse, prices)
    best = {(plus, meet): None for plus, meet in product((False, True), repeat=2)}
    # 0 = direct or exhausted, 1 = needs meeting, 2 = unresolved.
    def need(x, y, a, b):
        if x[2] or y[2] or x[0] & (1 << b) or y[0] & (1 << a):
            return 0
        return 1 if x[0] & y[0] else 2

    for f, g, r, t in product(fs, gs, rs, ts):
        cost = (f[1] | g[1] | r[1] | t[1]).bit_count()
        level = max(need(f, r, 0, 1), need(f, t, 0, 2), need(g, t, 1, 2))
        if level > 1:
            continue
        for plus in (False, True):
            if plus:
                level = max(level, need(g, r, 1, 1))
            for meet in (False, True):
                if level <= meet and (best[plus, meet] is None or cost < best[plus, meet]):
                    best[plus, meet] = cost
    return best, len(fs) * len(gs) * len(rs) * len(ts)


def varied_price(key):
    side, vertex, previous = key
    return 1 + (int(side == "r") + 2 * vertex + (previous or 0)) % 3


def check(prices):
    arcs = list(product(range(3), repeat=2))
    cases = vectors = tight = 0
    memo_max = union_max = Fraction()
    for mask in range(512):
        edges = [e for i, e in enumerate(arcs) if mask & (1 << i)]
        graph = Graph(range(3), edges)
        for inverse in (False, True):
            expected, n = brute(graph, inverse, prices)
            vectors += n
            for (plus, meeting), opt in expected.items():
                record, _ = compare(graph, DEMANDS, plus, inverse, meeting, prices=prices)
                bound = record["bound"]
                if not bound["exact"] or bound["lower"] != opt:
                    raise ArithmeticError("cut and all-vector union disagree")
                cases += 1
                memo_max = max(memo_max, Fraction(record["memo"]["paid"], opt))
                union_max = max(union_max, Fraction(record["union"]["paid"], opt))
                tight += record["union"]["paid"] == 2 * opt
    return dict(cases=cases, vectors=vectors, tight=tight, maximum_memo=str(memo_max),
                maximum_union=str(union_max), discrepancies=0)


def run():
    return dict(unit=check(Prices()), weighted=check(Prices(price=varied_price)), blocks=check(Prices(width=3)))


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, sort_keys=True))
