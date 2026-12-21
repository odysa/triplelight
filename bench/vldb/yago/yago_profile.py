"""Replay five genuine two-factor SELECT counts in a deterministic logical event model."""
import argparse
from collections import Counter
import json
from pathlib import Path
import sys

from yago_cases import CAP, GEO, LEFT, LOC, NEAR, POP, R, RIGHT, SUB, TYPE
from yago_graph import OX
from yago_oracle import Graph, count
from yago_reference import digest
from yago_source import require

sys.path.insert(1, str(Path(__file__).resolve().parents[1] / "crj"))
from oracle.graph import Graph as WalkGraph, complete
from oracle.rectangle import rectangle
from oracle.rectangle_cut import minimum_rectangle

BUDGET = 2_000_000


def rectangles(edges):
    def degree(p):
        return {s: len(row) for s, row in edges[p].items()}

    types = Counter(kind for row in edges[TYPE].values() for kind in row)
    classes = {s: 1 for s, values in edges[TYPE].items() if R + "Class" in values}
    yield "typed-targets", SUB, types, classes
    yield "located-count", LOC, degree(POP), degree(CAP)
    yield "duplicates-count", NEAR, Counter(LEFT), Counter(RIGHT)
    yield "capital-pairs", NEAR, degree(CAP), degree(CAP)
    yield "capital-points", NEAR, degree(CAP), degree(GEO)


def index(edges, left, right):
    """Order all factors and adjacency lists by Unicode scalar value of the IRI."""
    terms = set(edges)
    for row in edges.values():
        terms.update(row)
    ranks = {value: i for i, value in enumerate(sorted(terms | left.keys() | right.keys()))}
    arcs = [(ranks[s], ranks[t]) for s, values in edges.items() for t in values]
    graph = WalkGraph([ranks[v] for v in terms], arcs)
    return (graph, {ranks[x]: left[x] for x in sorted(left)}, {ranks[y]: right[y] for y in sorted(right)})


def area(a, b):
    """Sum min(lengths) weighted by the two survivor populations, without their product."""
    mass = [0, 0]
    ends = {}
    for side, lengths in enumerate((a, b)):
        for length, weight in lengths:
            mass[side] += weight
            ends.setdefault(length, [0, 0])[side] += weight
    total = previous = 0
    for stop, (left, right) in sorted(ends.items()):
        total += (stop - previous) * mass[0] * mass[1]
        mass[0] -= left
        mass[1] -= right
        previous = stop
    return total


def directional(profiles, targets):
    """All starts must exhaust unless every demanded target was discovered."""
    total = 0
    for f in profiles.values():
        hits = f.arrivals.keys() & targets.keys()
        total += max(f.arrivals[t] for t in hits) if len(hits) == len(targets) else f.length
    return total


def independent(graph, left, right):
    """Exact costs of paired, private searches with no interior meeting or cache."""
    def profiles(keys, edges):
        return {key: complete(key, edges, BUDGET) for key in keys}

    f = profiles(left, graph.forward)
    r = profiles(right, graph.reverse)

    def independent_cost(weighted):
        def histogram(traces, weights):
            return ((trace.length, weights[key] if weighted else 1) for key, trace in traces.items())
        return 2 * area(histogram(f, left), histogram(r, right))

    distinct, expanded = independent_cost(False), independent_cost(True)
    hits = output = 0
    for s, forward in f.items():
        for t in forward.arrivals.keys() & right.keys():
            reverse = r[t]
            saving = 2 * (min(forward.length, reverse.length)
                          - min(forward.arrivals[t], reverse.arrivals[s]))
            distinct -= saving
            expanded -= saving * left[s] * right[t]
            hits += 1
            output += left[s] * right[t]
    return dict(positive_pairs=hits, answer=output, independent_per_pair=distinct,
                independent_per_witness=expanded, forward=directional(f, right), reverse=directional(r, left))


def replay(graph, left, right):
    require(left and right, "empty factors")
    result = independent(graph, left, right)
    result.update(sources=len(left), targets=len(right), pairs=len(left) * len(right),
                  witnesses=sum(left.values()) * sum(right.values()),
                  smaller_factor="forward" if len(left) <= len(right) else "reverse")
    for labels in (False, True):
        optimum = minimum_rectangle(graph, left, right, labels=labels, max_events=BUDGET)
        result["optimum_label" if labels else "optimum"] = optimum.cost
        for matching in ((False, True) if labels else (False,)):
            trial = rectangle(graph, left, right, labels=labels, matching=matching, count_only=True)
            require(trial.count == result["answer"], "different path result")
            require(optimum.cost <= trial.work <= 2 * optimum.cost, "outside competitive interval")
            key = "matching" if matching else "labelled" if labels else "paired"
            result[key] = dict(events=trial.work, probes=trial.probes, bulk=trial.bulk,
                               inspected=trial.inspected, scanned=trial.scanned)
    return result


def instances(root):
    import pyoxigraph as ox
    require(ox.__version__ == OX, "wrong parser")
    source = root / "compact.nt"
    manifest = json.loads((root / "compact" / "manifest.json").read_bytes())
    require(digest(source) == manifest["nt"], "wrong graph")
    targets = {case["label"]: case["typed"] for case in manifest["cases"]}
    g = Graph(ox.parse(path=source, format=ox.RdfFormat.N_TRIPLES), ox)
    for name, predicate, left, right in rectangles(g.edges):
        yield name, manifest["nt"], targets[name], index(g.edges[predicate], left, right)


def run(root):
    with (root / "rectangles.jsonl").open("x") as out:
        for name, nt, target, args in instances(root):
            profile = replay(*args)
            require(count(profile["answer"]) == target, "different from direct aggregate")
            row = dict(label=name, nt=nt, **profile)
            print(json.dumps(row, sort_keys=True), file=out, flush=True)
            print(name, row["answer"], row["paired"]["events"], row["optimum"], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    args = parser.parse_args()
    run(args.root)
