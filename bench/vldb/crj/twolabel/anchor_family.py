"""A fixed predicate object and the first exterior labels are complementary."""
import argparse
from itertools import product
import json
from pathlib import Path

from ..oracle.cut import minimum
from ..oracle.graph import Graph, offline
from .comparator import optimum
from .product import count_product

SIZES = (2, 4, 8, 16, 32, 64)


def split(n, k):
    """Each source has two edges. Each target of the second edge has k earlier decoys."""
    if not n >= k >= 1:
        raise ValueError("expected n >= k >= 1")
    first, anchor, sink = k, k + 1, k + 2
    start = k + 3
    left = range(start, start + n)
    later = range(start + n, start + 2 * n)
    early = range(start + 2 * n, start + 3 * n)
    right = [*later, *early]
    arcs = [*product(left, [first, anchor]), *product([anchor, *range(k)], later),
            *product([first], early), *product(right, [sink])]
    graph = Graph(range(start + 3 * n), arcs)
    if list(left) != graph.reverse[anchor] or right != graph.reverse[sink]:
        raise ArithmeticError("wrong query factors")
    return graph, dict.fromkeys(left, 1), dict.fromkeys(right, 1), anchor


def outcome(n, k):
    graph, left, right, anchor = split(n, k)
    batch = offline(graph, product(left, right), True, False, max_cells=2_000_000)
    full = minimum(batch.meeting).cost
    if not all(batch.decisions.values()) or full != (k + 4) * n:
        raise ArithmeticError("incorrect full meeting formula")
    result = dict(n=n, decoys=k, pairs=2 * n * n, full=full, ablations={})
    for name, limit, marker in (("exterior", k, None), ("marker", 0, anchor), ("both", 1, anchor)):
        best = optimum(graph, left, right, True, False, limit, anchor=marker)
        if (name == "both" and best != full) or (name != "both" and best < n * n):
            raise ArithmeticError("incorrect separation")
        rows = {"cost": best}
        for order, columns in [("later_first", right), ("early_first", dict(reversed(right.items())))]:
            for matching in (False, True):
                replay = count_product(graph, left, columns, matching=matching, k=limit, anchor=marker)
                if replay.count != result["pairs"] or not best <= replay.work <= 2 * best:
                    raise ArithmeticError("incorrect count or work")
                rows[order + ("_matched" if matching else "_plain")] = replay.work
        result["ablations"][name] = rows
    return result


def experiment():
    for k in (1, 2):
        for n in SIZES:
            yield outcome(n, k)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    with args.output.open("x") as log:
        for row in experiment():
            print(json.dumps(row, sort_keys=True), file=log, flush=True)
