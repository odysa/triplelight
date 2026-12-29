"""All instances are tiny. No query engine, operating system counters or timers."""

from collections import Counter
from hashlib import sha256
from itertools import product
from pathlib import Path
import json
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from charges import certificate, matching
from cycle import Ring
from families import complete, formula, hub, obstruction, ramp
from fixture import relations, wire
from incidence import contract, encode, fold, require


def scalar(rels):
    p, q, r = rels
    return sum((z, x) in r for x, y in p for t, z in q if t == y)


def compare(graph, n):
    m = len(graph.arcs)
    expected, inspected, accepted = graph.priority()
    require(expected == n, "max root")
    require(inspected**2 <= m**3, "priority bound")
    pri = graph.forecast(graph.ordered())
    require(pri[:2] == (accepted, inspected), "order wedge identity")
    cw = graph.local()
    total, visited = graph.count(cw)
    phi, linear, _ = graph.forecast(cw)
    require((total, visited) == (n, phi), "oriented answer")
    require(linear == graph.mass() and 4*linear**2 <= m**3, "split bound")
    require(phi <= linear <= 2*accepted, "relative bound")
    return "less" if visited < accepted else "more" if visited > accepted else "same"


def all_relations():
    values = tuple(product((0, 2**64-1), repeat=2))
    atoms = [{e for j, e in enumerate(values) if mask >> j & 1} for mask in range(16)]
    blocks = [[fold(pairs, i) for i in (0, 1)] for pairs in atoms]
    pivots = Counter()
    result = Counter()
    positive = 0
    for ids in product(range(16), repeat=3):
        expected = scalar([atoms[i] for i in ids])
        positive += int(expected != 0)
        for anchors in product((0, 1), repeat=3):
            cover = [blocks[i][a] for i, a in zip(ids, anchors)]
            arcs, stat = contract(cover)
            require(216*expected <= stat["M"]**3, "cardinality bound")
            result[compare(Ring(arcs), expected)] += 1
            pivots["XYZ"[stat["pivot"]]] += 1
    return dict(graphs=16**3, positive=positive, assignments=sum(result.values()),
                chosen_pivot=pivots, local_wedges_vs_accepted_priority=result)


def all_orientations():
    edges = list(complete([1, 2, 1, 2]).arcs)
    trials = positive = 0
    status = Counter()
    for support in range(1 << len(edges)):
        selected = [e for i, e in enumerate(edges) if support >> i & 1]
        graph = Ring({e: 1+i*3 for i, e in enumerate(selected)})
        count = graph.direct()
        positive += int(count > 0)
        compare(graph, count)
        dual = matching(graph)
        best = 10**6
        for mask in range(1 << len(selected)):
            cw = {e for i, e in enumerate(selected) if mask >> i & 1}
            visits, charge, _ = graph.forecast(cw)
            require(graph.mass() <= charge and visits <= charge <= 2*visits, "orientation cost")
            for roots in product((0, 2), (1, 3)):
                for primary in (0, 1):
                    require(graph.count(cw, primary, roots) == (count, visits), "arbitrary arrows")
            polished = graph.polish(cw)
            require(graph.forecast(polished)[0] <= visits, "sweep monotonicity")
            best = min(visits, best)
            trials += 1
        require(dual == best, "matching optimum")
        local = graph.forecast(graph.local())[0]
        require(local <= 2*best, "approximation")
        status["exact" if local == best else "gap"] += 1
    return dict(supports=1 << len(edges), positive=positive, orientations=trials,
                evaluations=8*trials, local_vs_best=status)


def stress():
    examples = []
    for d in (2, 3, 4, 6, 8):
        graph, charges = obstruction(d)
        f = formula(d)
        require(f["support"] == len(graph.arcs) and graph.direct() == f["cycles"], "core size")
        require(graph.mass() == f["psi"], "core mass")
        require(graph.forecast(graph.local())[0] == certificate(graph, charges) == f["optimum"],
                "core lower bound")
        require(graph.priority()[2] >= f["every_priority_at_least"], "priority obstruction")
        compare(graph, f["cycles"])
        arcs, stat = contract(encode(graph.arcs), pivot=0)
        require(arcs == graph.arcs, "RDF representation")
        row = dict(**f, M=stat["M"], priority=graph.priority()[2], full_X=stat["pairs"][0])
        if d <= 4:
            rels = relations(graph)
            require(scalar(rels) == f["cycles"], "raw triangle")
            for anchors in product((0, 1), repeat=3):
                cover = [fold(pairs, a) for pairs, a in zip(rels, anchors)]
                compare(Ring(contract(cover)[0]), f["cycles"])
            data = wire(rels)
            row.update(raw_triples=len(data)//24, fixture_sha256=sha256(data).hexdigest())
        examples.append(row)
    return examples


def controls():
    n = 7
    dense = complete([n]*4)
    optimum = 2*n**3
    lower = certificate(dense, dict.fromkeys(dense.arcs, n), 2)
    require(lower == 2*optimum, "dense dual")
    require(dense.count(dense.local()) == (n**4, optimum), "even ties")
    require(dense.count(dense.local("clockwise")) == (n**4, 2*optimum), "tight factor")
    star = hub(48)
    cover = encode(star.arcs)
    arcs, stat = contract(cover)
    require(stat["pairs"] == [48**2, 48, 48] and arcs == star.arcs, "hub")
    compare(star, 48)
    invalid = [((0,), (0,)), ((1,), (0,)), ((0,), (1,))]
    for f in (lambda: contract([invalid]*3), lambda: contract(cover, 1),
              lambda: certificate(dense, dict.fromkeys(dense.arcs, n)),
              lambda: certificate(dense, {((0,0),(1,0)): n, ((1,0),(2,0)): n})):
        try:
            f()
        except ValueError:
            continue
        raise ValueError("invalid instance accepted")
    # One graph contains an untyped four-cycle on just two parts.
    compare(complete([2, 2, 0, 0]), 0)
    big = 2**32-1
    g = Ring({e: big if e[0][0] in (1, 2) else 1 for e in complete([1]*4).arcs})
    compare(g, big*big)
    return dict(dense_width=n, optimal=optimum, clockwise_cost=2*optimum, hub=stat)


def negative():
    out = []
    for k, n in ((8, 4), (8, 12), (12, 8)):
        g = ramp(k, n)
        expected = sum((n+j)*(n+(j+1) % k) for j in range(k))
        require(g.direct() == expected and contract(encode(g.arcs), 0)[0] == g.arcs,
                "ramp lift or cycle count")
        require(all(len(g.adj[u][0]) != len(g.adj[v][1]) for u, v in g.arcs), "strict choices")
        compare(g, expected)
        local = g.local()
        other = {e for e in g.arcs if e[0][0] % 2 == 0}
        part_cost = g.forecast(other)[0]
        initial = g.forecast(local)[0]
        final = g.forecast(g.polish(local))[0]
        require(initial >= (k-1)*n**3 and part_cost < initial and final <= initial, "ramp gap")
        out.append(dict(k=k, n=n, support=len(g.arcs), cycles=expected, local=initial,
                        part_order=part_cost, filtered_priority=g.priority()[2], polished=final))
    return out


def results():
    return dict(rdf=all_relations(), weighted=all_orientations(), core=stress(),
                controls=controls(), strict_counterexamples=negative(),
                symbolic_only=[formula(d) for d in (16, 64, 256)])


if __name__ == "__main__":
    data = (json.dumps(results(), sort_keys=True, indent=2)+"\n").encode()
    if sys.argv[1:] == ["--generate"]:
        sys.stdout.buffer.write(data)
    else:
        require(not sys.argv[1:] and data == (HERE/"expected.json").read_bytes(), "replay")
        print("verified", sha256(data).hexdigest())
