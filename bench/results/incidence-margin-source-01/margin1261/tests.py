"""Exhaustive simple graphs and deterministic graph samples."""
import random
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from plan import Band, plan, need
from execute import evaluate
from solve import policies


def check_graph(m, n, edges, rng, inverse=False):
    rows, cols = [[] for _ in range(m)], [[] for _ in range(n)]
    for i, j in edges:
        rows[i].append(j)
        cols[j].append(i)

    def bands(lists, weighted):
        if weighted:
            return [Band(len(s), rng.randrange(-3, 4), rng.randrange(10)) for s in lists]
        return [Band(len(s), len(s), m-len(s) if inverse else len(s)) for s in lists]

    kinds = set()
    for weighted in (False, True):
        r, c = bands(rows, weighted), bands(cols, weighted)
        expected = sum(r[i].message * c[j].message for i, j in edges)
        probes = set()

        def visit(axis, k):
            need((axis, k) not in probes, "charged twice")
            probes.add((axis, k))
            return (rows if axis == 0 else cols)[k]
        value, cost = evaluate(r, c, lambda i: visit(0, i), lambda j: visit(1, j))
        need(value == expected, ("answer", m, n, edges, value, expected))
        need(cost == sum((r, c)[i][j].price for i, j in probes), "charge")
        if not weighted:
            def compact(side):
                return [Band(k, k, m-k if inverse else k, v) for k, v in Counter(map(len, side)).items()]
            first = plan(compact(rows), compact(cols))
            need(first == plan(r, c), "compressed schedule")
            kinds.update(p.kind for p in first)
    return kinds


def fixtures():
    for t in [3, 4, 103, 1000000007]:
        d = [Band(x, x, x, n) for x, n in [(t+1, 1), (t, t-1), (1, 2)]]
        p, = plan(d, d)
        need((p.kind, p.row, p.col) == ("high", t, t), "core")
        need(p.cost == 4 and p.row_only == p.col_only == t+3, "core costs")
    graph = b"frame\tside\tdegree\tcount\n0\tR\t4\t1\n0\tR\t3\t2\n0\tR\t1\t2\n"
    graph += graph.split(b"\n", 1)[1].replace(b"R", b"C")
    body, _, totals = policies(graph, 1, 12)
    need(body.endswith(b"0\t0\t5\thigh\t3\t3\n") and totals["mixed"] == 4, "wire policy")
    for bad in (graph[:-1], graph.replace(b"4", b"9"), graph.replace(b"R", b"C"),
                graph.replace(b"R\t4", b"R\t3"), graph.replace(b"1\n", b"01\n")):
        try:
            policies(bad, 1, 12)
        except ValueError:
            continue
        raise ValueError("accepted malformed or infeasible histogram")


def run(tiny):
    rng = random.Random(1261)
    fixtures()
    found = Counter()
    total = 0
    for m, n in [(0, 3), (3, 0), (2, 3), (3, 3)] + ([] if tiny else [(3, 4), (4, 4)]):
        for bits in range(1 << (m*n)):
            graph = [divmod(k, n) for k in range(m*n) if bits & (1 << k)]
            found.update(check_graph(m, n, graph, rng))
            total += 1

    for _ in range(11 if tiny else 8192):
        m, n = rng.randrange(2, 18), rng.randrange(2, 18)
        p = rng.random()
        edges = [(i, j) for i in range(m) for j in range(n) if rng.random() < p]
        found.update(check_graph(m, n, edges, rng))
        total += 1

    for t in range(3, 9):
        edges = {(i, j) for i in range(t) for j in range(t)}
        edges.update([(0, t), (t, 0), (t+1, t+1)])
        for side in (edges, {(i, j) for i in range(t+2) for j in range(t+2)} - edges):
            found.update(check_graph(t+2, t+2, sorted(side), rng, side is not edges))
            total += 1

    need(set(found) == {"row", "col", "low", "high", "forced"}, "missing strategy")
    print(f"{total} graphs, {total * 2} answers, 5 refusals,", sorted(found.items()))


if __name__ == "__main__":
    need(sys.argv[1:] in (["tiny"], ["full"]), "tiny or full")
    run(sys.argv[1] == "tiny")
