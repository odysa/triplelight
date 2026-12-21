"""Exact prefix optimum for two targets by sweeping compressed forward levels."""
import argparse
from collections import Counter
from itertools import groupby, product
import json
from pathlib import Path

from yago_family import load, relations, save, siblings
from yago_source import require
from oracle.cut import Allocation, Certificate, minimum
from oracle.graph import offline


def levels(first, second):
    """Yield two reverse thresholds and the count of forward levels they buy."""
    events = sorted((x, axis, y) for axis, cert in enumerate((first, second)) for x, y in cert.points)
    active = [0, 0]
    previous = 0
    for end, axis, need in events:
        if end > previous:
            yield active[0], active[1], end - previous
            previous = end
        active[axis] = need


class PrefixMinimum:
    """Subtract one weight from a suffix. Store adjacent differences and their prefix minima."""
    def __init__(self, values):
        self.size = 1 << (len(values) - 1).bit_length()
        self.sums = [0] * (2 * self.size)
        self.best = [(float("inf"), 0)] * (2 * self.size)
        previous = 0
        for i, value in enumerate(values, self.size):
            self.sums[i] = value - previous
            self.best[i] = (self.sums[i], value)
            previous = value
        for i in reversed(range(1, self.size)):
            self.combine(i)

    def combine(self, i):
        left, right = 2 * i, 2 * i + 1
        self.sums[i] = self.sums[left] + self.sums[right]
        value, key = self.best[right]
        self.best[i] = min(self.best[left], (self.sums[left] + value, key))

    def activate(self, index, weight):
        i = self.size + index
        self.sums[i] -= weight
        self.best[i] = (self.sums[i], self.best[i][1])
        while i > 1:
            i //= 2
            self.combine(i)

    def minimum(self):
        return self.best[1]


def solve(demands, targets):
    """Each source must demand both targets. Return a feasible allocation and size diagnostics."""
    one, two = targets
    rows = sorted({s for s, _ in demands})
    require(one != two and len(demands) == len(rows) * 2, "expected two distinct targets per source")
    weights = Counter()
    groups = 0
    for s in rows:
        for x, y, w in levels(demands[s, one], demands[s, two]):
            weights[x, y] += w
            groups += 1
    base = sum(weights.values())
    ys = sorted({0, *(y for _, y in weights)})
    ranks = {v: i for i, v in enumerate(ys)}
    tree = PrefixMinimum(ys)
    best = (base, 0, 0)
    for x, cells in groupby(sorted(weights), key=lambda point: point[0]):
        for cell in cells:
            tree.activate(ranks[cell[1]], weights[cell])
        cost, y = tree.minimum()
        best = min(best, (base + x + cost, x, y))
    cost, x, y = best
    chosen = {one: x, two: y}
    prefix = {s: max(next(f for f, r in demands[s, t].points if r <= chosen[t]) for t in chosen)
              for s in rows}
    result = Allocation(prefix, chosen)
    result.check(demands)
    require(result.cost == cost, "incorrect sweep allocation")
    return result, dict(levels=base, groups=groups, thresholds=len(weights))


def verify(demands, right):
    solution, size = solve(demands, right)
    other = minimum(demands)
    require(solution.cost == other.cost, "sweep and general cut disagree")
    return dict(cost=solution.cost, forward=sum(solution.forward.values()),
                reverse=list(solution.reverse.values()), **size)


def measure(root, output):
    rows = {r["label"]: r for r in map(json.loads, (output / "rectangles.jsonl").read_bytes().splitlines())}
    edges, graph = load(root)
    with (output / "sweep.jsonl").open("x") as log:
        for label, paths, left, right in relations(edges, siblings):
            require(len(right) == 2, "expected a two-target probe")
            batch = offline(paths, product(left, right), True, False,
                            max_events=2_000_000, max_cells=2_000_000)
            require(sum(batch.decisions.values()) == rows[label]["answer"], "answer mismatch")
            direct = verify(batch.one_sided, right)
            joined = verify(batch.meeting, right)
            require(direct["cost"] == rows[label]["optimum"] and
                    joined["cost"] <= rows[label]["optimum_label"], "inconsistent certificate families")
            result = dict(label=label, nt=graph["sha256"], offline_events=batch.work,
                          paired=direct, all_interiors=joined)
            print(json.dumps(result, sort_keys=True), file=log, flush=True)
            print(label, direct["cost"], joined["cost"], joined["forward"], joined["reverse"], flush=True)


def exhaustive(height):
    """Enumerate all monotone threshold pairs on a two-by-two demand at the given height."""
    shapes = set()
    for a, b in product(range(height + 1), repeat=2):
        options = list(product(range(1, a), range(1, b)))
        for mask in range(1 << len(options)):
            meet = [v for bit, v in enumerate(options) if mask & (1 << bit)]
            shapes.add(Certificate.witnesses(a, b, meet))
    shapes = sorted(shapes, key=lambda item: item.points)
    # Direct enumeration of every reverse vector. Row prefixes then have a unique minimal choice.
    vectors = list(product(range(height + 1), repeat=2))
    costs = {}
    for i, j in product(shapes, repeat=2):
        costs[i, j] = [max(next(a for a, b in i.points if b <= x), next(a for a, b in j.points if b <= y))
                       for x, y in vectors]
    trials = 0
    for a, b, c, d in product(shapes, repeat=4):
        exact = min(x + y + h + k for (x, y), h, k in zip(vectors, costs[a, b], costs[c, d]))
        optimum, _ = solve({(0, 0): a, (0, 1): b, (1, 0): c, (1, 1): d}, [0, 1])
        require(exact == optimum.cost, "sweep and exhaustive reverse vectors disagree")
        trials += 1
    return dict(height=height, staircases=len(shapes), vectors=len(vectors), trials=trials)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    measure(args.root, args.output)
    save(args.output / "exhaustive.json", exhaustive(3))
