"""Recompute the paper example with the repository's untimed reference models.

From the repository root, run python3 -B -m docs.vldb.example.check.
The graph reader accepts only this fixture's whitespace-delimited IRI triples.
The query equations below do not use an RDF engine or a query planner.
"""

from pathlib import Path

from bench.vldb.crj.oracle import cover, cut, graph, replay
from bench.vldb.crj.twolabel.comparator import optimum
from bench.vldb.crj.twolabel.product import count_product


def read_fixture():
    base = Path(__file__).parent
    query = (base / "weighted.rq").read_text(encoding="ascii")
    restrictions = [f"?s <urn:{p}> <urn:{p.upper()}> ." for p in "abc"]
    expected = [
        "SELECT (COUNT(*) AS ?count) WHERE {",
        *restrictions,
        "?t <urn:d> <urn:D> .",
        "?s <urn:left> ?l .",
        "?t <urn:right> ?r .",
        "?s <urn:edge>+ ?t .",
        "}",
    ]
    if [line.strip() for line in query.splitlines()] != expected:
        raise ValueError("the query no longer matches the equations")
    if query not in (base.parent / "paper.md").read_text(encoding="utf-8"):
        raise ValueError("the manuscript differs from the example query")
    triples = set()
    with (base / "graph.nt").open(encoding="ascii") as source:
        for line in source:
            s, p, o, stop = line.split()
            if stop != "." or not all(v.startswith("<urn:") and v.endswith(">")
                                      for v in (s, p, o)):
                raise ValueError("expected a fixture triple")
            triples.add((s[5:-1], p[5:-1], o[5:-1]))
    return triples


def check():
    triples = read_fixture()
    nodes = sorted({v for s, _, o in triples for v in (s, o)})
    rank = {v: i for i, v in enumerate(nodes)}
    edges = {(s, o) for s, p, o in triples if p == "edge"}
    ordered = graph.Graph(rank.values(), [(rank[s], rank[t]) for s, t in edges])

    # Independent fixed point. Starting from edges gives positive closure.
    paths = set(edges)
    while True:
        extended = paths | {(s, t) for s, x in paths for y, t in edges if x == y}
        if extended == paths:
            break
        paths = extended

    def subjects(p):
        return {s for s, pred, o in triples if pred == p and o == p.upper()}

    a = subjects("a")
    sources = sorted(a & subjects("b") & subjects("c"))
    targets = sorted(subjects("d"))
    unweighted = {(s, t) for s in sources for t in targets if (s, t) in paths}
    unary = {(s, t) for s in a for t in targets if (s, t) in paths}
    original = [(s, l, t, r) for s in sources for t in targets
                for x, p, l in triples if s == x and p == "left"
                for y, q, r in triples if t == y and q == "right"]
    accepted = [row for row in original if (row[0], row[2]) in paths]
    if (len(triples), len(original), len(accepted), len(unweighted), len(unary)) != (25, 12, 11, 3, 4):
        raise ValueError("fixture or query answers changed")

    def factor(domain, predicate):
        return {rank[x]: sum(s == x and p == predicate for s, p, _ in triples) for x in domain}

    left, right = factor(sources, "left"), factor(targets, "right")
    pairs = [(s, t) for s in left for t in right]
    truth = {(s, t): (nodes[s], nodes[t]) in paths for s, t in pairs}
    if sum(left[s] * right[t] for s, t in pairs if truth[s, t]) != len(accepted):
        raise ValueError("weighted result differs from enumerating bindings")
    print("weighted 11, unweighted 3, unary 4")
    model = graph.offline(ordered, pairs, plus=True, inverse=False)
    if model.decisions != truth:
        raise ValueError("offline verdicts differ from transitive closure")
    for name, certs, cost in (("direct", model.one_sided, 11), ("meeting", model.meeting, 8)):
        if cut.minimum(certs).cost != cost or cut.brute_force(certs).cost != cost:
            raise ValueError(f"wrong optimum for {name}")
        print(f"{name} optimum {cost}")
    expected = {"forward": 12, "reverse": 11, "heuristic": 12, "independent": 30,
                "paired": 22, "meeting": 14}
    for name, work in expected.items():
        trace = replay.simulate(ordered, pairs, True, False, name)
        decisions = {(s, t): value for _, s, t, _, value in trace["decisions"]}
        if decisions != truth or len(trace["events"]) != work:
            raise ValueError(f"wrong answer or event count for {name}")
        print(f"{name} events {work}")
    for reverse in (False, True):
        verdicts, roots, work = cover.run(ordered, pairs, True, False, reverse)
        if verdicts != truth or roots != 2 or work != (11 if reverse else 12):
            raise ValueError("unexpected root cover")
        print(f"cover reverse preference {reverse}, roots {roots}, events {work}")
    for labels in (1, 2):
        target = optimum(ordered, left, right, True, False, labels)
        run = count_product(ordered, left, right, k=labels, matching=True)
        if (target, run.work, run.bulk, run.count) != (8, 12, 9, 11):
            raise ValueError("unexpected matching-first count")
        print(f"{labels} labels, optimum {target}, events {run.work}, bulk {run.bulk}")


if __name__ == "__main__":
    check()
