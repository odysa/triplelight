"""Optional floating-point discovery of a small exact game certificate.

Run group_basis.certificate separately. Neither a pivot tolerance nor
solver termination is evidence of a bound on the value of a game.
"""
import argparse
import json

from .group_basis import certificate, column
from .group_random import grid, level, systematic


def invert(matrix):
    """Initialize from a systematic grid with one order per active label."""
    n = len(matrix)
    rows = [list(row)+[float(i == j) for j in range(n)] for i, row in enumerate(matrix)]
    for j in range(n):
        i = max(range(j, n), key=lambda i: abs(rows[i][j]))
        rows[i], rows[j] = rows[j], rows[i]
        divisor = rows[j][j]
        if abs(divisor) < 1e-10:
            return None
        rows[j] = [x/divisor for x in rows[j]]
        for k in range(n):
            if k != j and rows[k][j]:
                scale = rows[k][j]
                rows[k] = [x-scale*y for x, y in zip(rows[k], rows[j], strict=True)]
    return [row[n:] for row in rows]


def initialize(instance, labels, level_bound):
    n = len(labels)
    for bits in (32, 36, 40, 48, 56, 64):
        _, inclusion = grid(instance, level_bound, bits)
        orders = [probes for _, probes in systematic(inclusion)]
        if len(orders) > n or max(max(t, default=-1) for t in orders) >= len(orders):
            continue
        vectors = [column(instance, labels, seq) for seq in orders]
        # The grid can leave a short tail inactive. A zero-cost surplus
        # column keeps each such constraint available to later pivots.
        for i in range(len(orders), n):
            vectors.append([-int(k == i) for k in range(n)])
            orders.append(None)
        matrix = list(zip(*vectors, strict=True))
        inverse = invert(matrix)
        if inverse and min(map(sum, inverse)) > 0:
            return orders, inverse
    raise ValueError("no strictly feasible grid basis")


def response(instance, labels, target, sizes):
    """Insert one probe at a time into a prefix of the available words."""
    ordered = sorted(range(len(labels)), key=lambda i: (labels[i][0], -target[i]))
    best = -float("inf")
    for r in sizes:
        gain = [0.]+[-float("inf")]*r
        witness = [()]*(r+1)
        saving = instance.s-r
        for k, i in enumerate(ordered, 1):
            price = instance.cap-labels[i][2]-saving
            w = target[i]
            for j in range(min(r, k), 0, -1):
                score = gain[j-1]+(price-j)*w
                if score > gain[j]:
                    gain[j] = score
                    witness[j] = witness[j-1]+(i,)
        score = gain[r]+saving*sum(target)
        if score > best:
            best = score
            answer = witness[r]
    return answer


def discover(instance, limit):
    """Search for a square basis on the strictly positive part of the dual."""
    bound, weights, _ = level(instance)
    labels = list(instance.labels())[:len(weights)]
    n = len(labels)
    basis, inverse = initialize(instance, labels, bound)
    sizes = [instance.s]
    for _ in range(limit):
        values = list(map(sum, inverse))
        active = [row for col, row in zip(basis, inverse, strict=True) if col is not None]
        target = list(map(sum, zip(*active, strict=True)))
        entering = response(instance, labels, target, sizes)
        gain = column(instance, labels, entering)
        if sum(x*y for x, y in zip(target, gain, strict=True)) <= 1+1e-10:
            if len(sizes) == 1:
                sizes = range(instance.s+1)
                continue
            orders = [list(seq) for seq in basis if seq is not None]
            lo, hi, *_ = certificate(instance, orders)
            if lo != hi:
                raise ValueError("pricing stopped without an exact certificate")
            return orders
        direction = [sum(x*y for x, y in zip(row, gain, strict=True)) for row in inverse]
        pivot = min((max(0, x)/h, -h, i)
                    for i, (x, h) in enumerate(zip(values, direction, strict=True)) if h > 1e-10)[-1]
        basis[pivot] = entering
        row = [x/direction[pivot] for x in inverse[pivot]]
        for i, d in enumerate(direction):
            if i != pivot and d:
                inverse[i] = [x-d*z for x, z in zip(inverse[i], row, strict=True)]
        inverse[pivot] = row
    raise ValueError("pivot limit reached without an exact certificate")


if __name__ == "__main__":
    from .group_random_report import panel

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("groups", type=int)
    parser.add_argument("--limit", type=int, default=150000)
    args = parser.parse_args()
    print(json.dumps(discover(panel(args.groups), args.limit), separators=(",", ":")))
