"""Parallel truth tables for every small directed graph. Each bit is a graph, never a term."""

from functools import reduce
from operator import or_
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))

from peeling import require


def bitplane(index, size):
    """Bit i of the result is bit index of integer i."""
    step = 1 << index
    value = ((1 << step) - 1) << step
    while 2 * step < size:
        value |= value << (2 * step)
        step *= 2
    return value


def combine(a, b):
    return [[x | y for x, y in zip(s, t, strict=True)] for s, t in zip(a, b, strict=True)]


def restrict(arcs, active):
    return [[edge & active[i] & active[j] for j, edge in enumerate(row)] for i, row in enumerate(arcs)]


def reach(arcs):
    """Boolean Floyd–Warshall for paths of positive length only."""
    work = [list(row) for row in arcs]
    for via in range(len(arcs)):
        pivot = work[via]
        for i, row in enumerate(work):
            work[i] = [x | (row[via] & y) for x, y in zip(row, pivot, strict=True)]
    return work


def diag(matrix):
    return [row[i] for i, row in enumerate(matrix)]


def disjoin(values):
    return reduce(or_, values, 0)


def trim(arcs, full):
    """Parallel deletions by simultaneous rounds, separate from the queue algorithm."""
    live = [full] * len(arcs)
    for _ in range(len(arcs) + 1):
        induced = restrict(arcs, live)
        updated = [disjoin(out) & disjoin(inc)
                   for out, inc in zip(induced, zip(*induced, strict=True), strict=True)]
        if live == updated:
            break
        live = updated
    else:
        raise ValueError("unstable deletion rounds")
    paths = reach(arcs)
    positive = diag(paths)
    for i, mask in enumerate(live):
        from_cycle = disjoin(paths[j][i] & hit for j, hit in enumerate(positive))
        to_cycle = disjoin(paths[i][j] & hit for j, hit in enumerate(positive))
        require(mask == from_cycle & to_cycle, "cycle-to-cycle characterization")
    require(diag(reach(induced)) == positive, "lost return walk")
    return live, positive


def difference(bigger, smaller):
    """Graph assignments where at least one required endpoint was lost."""
    require(all((x & y) == y for x, y in zip(bigger, smaller, strict=True)), "spurious answer")
    return disjoin(x ^ y for x, y in zip(bigger, smaller, strict=True))


def graph_family(n, labels):
    count = 1 << (labels * n * n)
    support = (1 << count) - 1
    matrices = [[[bitplane((color*n + i)*n + j, count) for j in range(n)] for i in range(n)]
                for color in range(labels)]
    union = reduce(combine, matrices)
    core, exact = trim(union, support)
    result = dict(vertices=n, labels=labels, graphs=count,
                  strict_superset=difference(core, exact).bit_count())
    if labels == 1:
        return result
    singles, peeled = [], []
    for layer in matrices:
        keep, hits = trim(layer, support)
        require(all((x & y) == x for x, y in zip(keep, core, strict=True)), "nonmonotone core")
        require(trim(restrict(layer, core), support) == (keep, hits), "unsafe shared reduction")
        singles.append(hits)
        peeled.append(restrict(layer, keep))
    separate_hits = [disjoin(nodes) for nodes in zip(*singles, strict=True)]
    separate_trim = diag(reach(reduce(combine, peeled)))
    miss_hits = difference(exact, separate_hits)
    miss_trim = difference(exact, separate_trim)
    require((miss_hits & miss_trim) == miss_trim, "split loss inclusion")
    result.update(split_answers_miss=miss_hits.bit_count(), split_cores_miss=miss_trim.bit_count(),
                  split_cores_rescue=(miss_hits ^ miss_trim).bit_count())
    return result


def counts():
    return [graph_family(4, 1), graph_family(3, 2)]


if __name__ == "__main__":
    print(counts())
