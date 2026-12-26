"""Exact tiny-graph oracle. No bounds, packing heuristics or layout imports."""

from functools import cache


def optimum(edges, weights, capacity):
    """Return the least integer visit cost at each copy budget by exhaustive DP.

    Number three obligations per edge. A partition of obligations into parts
    specifies which pages each exact-prefix query reads. Paying for an item
    once within a part suffices even if several of its obligations use it.
    """
    if not (0 < capacity and len(edges) <= 4):
        raise ValueError("invalid capacity or exponential oracle beyond four edges")
    prefixes = []
    for s, p, o in edges:
        prefixes.extend(((0, s, p), (1, p, o), (2, s, o)))

    n = len(edges)
    inf = 1 + sum(weights[q] for q in prefixes)
    end = 1 << (3 * n)
    blocks = [None] * end
    for mask in range(1, end):
        items, pages = set(), set()
        rest = mask
        while rest:
            leg = (rest & -rest).bit_length() - 1
            items.add(leg // 3)
            pages.add(prefixes[leg])
            rest &= rest - 1
        if len(items) <= capacity:
            blocks[mask] = (len(items), sum(weights[q] for q in pages))

    @cache
    def solve(todo):
        if not todo:
            return ((0, 0),)
        best = {}
        anchor = todo & -todo
        candidates = todo ^ anchor
        choice = candidates
        while True:
            block = blocks[choice | anchor]
            if block is not None:
                used, price = block
                for rest, cost in solve(candidates ^ choice):
                    k = rest + used
                    best[k] = min(best.get(k, inf), cost + price)
            if not choice:
                return tuple(sorted(best.items()))
            choice = (choice - 1) & candidates

    exact = dict(solve(end - 1))
    solve.cache_clear()
    frontier = []
    current = inf
    for used in range(n, 3 * n + 1):
        current = min(current, exact.get(used, inf))
        if current >= inf:
            raise ArithmeticError("missing single-copy layout")
        frontier.append(current)
    return frontier
