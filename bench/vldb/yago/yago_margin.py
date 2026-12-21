"""A posteriori bounds for each direction using only sparse positive neighborhoods."""
import argparse
from collections import Counter
import json
from pathlib import Path

from yago_profile import BUDGET, complete, instances
from yago_source import require

DEPTHS = (0, 1, 2, 3, "all")


def lower_price(edges, root, depth):
    """Visited arcs plus one mandatory list-end per distinct reached vertex, including root."""
    if depth == "all":
        return complete(root, edges, BUDGET).length
    visited = {root}
    frontier = {root}
    arcs = 0
    for _ in range(depth):
        reached = set()
        for s in frontier:
            row = edges.get(s, ())
            arcs += len(row)
            reached.update(row)
        frontier = reached - visited
        visited.update(frontier)
        if not frontier:
            break
    return len(visited) + arcs


def margins(forward, reverse, possible):
    """Lower bound on excess over full forward cost if a specified row is not exhausted."""
    total = sum(forward.values())
    opposite = sum(reverse.values())
    rows = Counter()
    for source, targets in possible.items():
        for target in targets:
            rows[target] += forward[source]
    for source in forward:
        targets = possible[source]
        biclique = sum(reverse[t] for t in targets) + max((rows[t] for t in targets), default=0)
        yield source, opposite - max(total, biclique)


def analyze(forward, reverse, left, right):
    prices, hits = {}, {}
    for s in left:
        trace = complete(s, forward, BUDGET)
        prices[s] = trace.length
        hits[s] = trace.arrivals.keys() & right.keys()
    evidence = []
    for depth in DEPTHS:
        opposite = {t: lower_price(reverse, t, depth) for t in right}
        bounds = dict(margins(prices, opposite, hits))
        evidence.append(dict(depth=depth, opposite_lower=sum(opposite.values()),
                             margin=min(bounds.values()), forced=sum(b > 0 for b in bounds.values())))
    return dict(cost=sum(prices.values()), positives=sum(map(len, hits.values())), evidence=evidence)


def run(root):
    records = {r["label"]: r for r in map(json.loads, (root / "rectangles.jsonl").read_bytes().splitlines())}
    with (root / "margins.jsonl").open("x") as out:
        for name, nt, _, (graph, left, right) in instances(root):
            reference = records[name]
            require(nt == reference["nt"], "different graph")
            row = dict(label=name, nt=nt)
            for direction, factors in (("forward", (left, right)), ("reverse", (right, left))):
                result = analyze(*graph.orient(direction == "reverse"), *factors)
                require(result["positives"] == reference["positive_pairs"], "different positive relation")
                for event in result["evidence"]:
                    if event["margin"] >= 0:
                        require(result["cost"] == reference["optimum_label"] == reference["optimum"],
                                "directional certificate and cut disagree")
                row[direction] = result
            print(json.dumps(row, sort_keys=True), file=out, flush=True)
            print(name, *[[event["margin"] for event in row[key]["evidence"]]
                          for key in ("forward", "reverse")], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    args = parser.parse_args()
    run(args.root)
