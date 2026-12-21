"""Certify a native call schedule using edge prices and all capped interval inequalities."""
from heapq import heappop, heappush

from audit_pack import require
from paired_interval import backward
from paired_route import CAP


def constraints(column, charge, call, cap):
    """Maximum contiguous excess under a width budget, independent of the score deques."""
    heap = []
    excess = limit = start = window = checked = 0
    for i, ((_, width), weight) in enumerate(zip(column, charge, strict=True)):
        require(0 < width <= cap, "invalid certificate widths")
        heappush(heap, (excess, limit))
        excess += weight - width
        limit += width
        while heap[0][1] < limit - cap:
            heappop(heap)
        require(excess - heap[0][0] <= call, "interval exceeds its call price")
        window += width
        while window > cap:
            window -= column[start][1]
            start += 1
        checked += i - start + 1
    return checked


def certify(columns, cover, weights, call, cap=CAP):
    """Check every possible overlap and the implicit call family, including empty padding frames."""
    require(call >= 0 and cap > 0 and cover.charge == cover.physical(columns, cap).score(call),
            "incorrect physical score")
    require(sum(weights) == cover.charge, "primal and dual costs differ")
    charges = [[0] * len(column) for column in columns]
    for (a, b), amount in zip(backward(columns), reversed(weights), strict=True):
        require(type(amount) is int and amount >= 0, "invalid edge weight")
        require(cover.chosen[0][a] or cover.chosen[1][b], "uncovered overlap")
        charges[0][a] += amount
        charges[1][b] += amount
    return sum(constraints(column, row, call, cap) for column, row in zip(columns, charges, strict=True))
