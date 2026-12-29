"""Cross-check projected faces, including reverse-optimal choices."""

from collections import Counter
from itertools import product
import json
from pathlib import Path
from random import Random
import sys
import os

HERE = Path(__file__).resolve().parent
GAME = Path(sys.argv[1]).resolve()
sys.path[:0] = [str(HERE), str(GAME), str(GAME.parents[2])]
from moves import verify_columns, chain
from residual import Capture, expect
from resolve import expose
from brute import Graph, trace
from inspect_price import Inspector
from bench.vldb.crj.oracle.cut import _Flow
from bench.vldb.crj.prefixes.flow import verify as verify_flow


def networks():
    """Compare all projected optima with exhaustive binary cuts."""
    rng = Random(330)
    counts = Counter()
    for nodes in range(2, 10):
        for _ in range(50):
            graph = _Flow()
            for _ in range(nodes):
                graph.node()
            arcs = []
            for _ in range(rng.randrange(3 * nodes + 1)):
                s, t = rng.sample(range(nodes), 2)
                cap = rng.randrange(5)
                arcs.append((s, t, cap))
                graph.arc(s, t, cap)
            stop = rng.randint(2, nodes)
            tap = Capture(stop, verify_flow, os.getenv("TL_PRICE_PROPOSAL"))
            value, _ = tap(graph, 0, 1)
            want = set()
            for mask in product((0, 1), repeat=nodes - 2):
                side = (1, 0, *mask)
                charge = sum(w for s, t, w in arcs if side[s] and not side[t])
                counts["cuts"] += 1
                expect(charge >= value, "suboptimal max flow")
                if charge == value:
                    want.add(bytes(side[:stop]))
            got = list(map(bytes, tap.finish().sides(256)))
            expect(len(got) == len(want) and set(got) == want, "projected cuts")
            labels, _, n = chain(tap)
            for j in range(n + 1):
                row = bytes((c == -1 or 0 < c <= j) for c in labels)
                expect(row in want, "nonoptimal chain member")
                counts["chain_cuts"] += 1
            counts.update(graphs=1, optima=len(got))
    return counts


def rooted():
    counts = Counter()
    arcs = list(product(range(2), repeat=2))
    cases = [[uv for j, uv in enumerate(arcs) if mask >> j & 1] for mask in range(16)]
    for edges, keys, plus, inv, meet in product(cases, cases[1:], range(2), range(2), range(2)):
        streams, tape, old, spans, constraints = trace(edges, keys, bool(plus), bool(inv), meet)
        if not streams:
            counts["free"] += 1
            continue
        r = max(sum(v[0] == side for v in streams) for side in "fr")
        prices = ((1, 2), (2, 1)) if r == 2 else ((1, 1),)
        values = {}
        for lengths in product(*spans):
            counts["vectors"] += 1
            if all(mat[lengths[i]][lengths[j]] for i, j, mat in constraints):
                hits = Counter(c for n, s in zip(lengths, streams.values(), strict=True)
                               for c in s.cells[:n])
                values[lengths] = sum(w * min(m, k) for k, w in prices for m in hits.values())
        optimum = min(values.values())
        wanted = {plan for plan, value in values.items() if value == optimum}
        viewer = Inspector(Graph({0, 1}, edges), tape, old, None)
        net, tap, rounds = expose(viewer, prices, verify_flow, optimum, os.getenv("TL_PRICE_PROPOSAL"))
        verify_columns(net, tap, prices, wanted, streams, counts)
        face = tap.finish()
        got = []
        for side in face.sides(256):
            vector = tuple(max((n for n, v in net.marks[key].items()
                                if bool(side[v]) == (key[0] == "r")), default=0)
                           for key in streams)
            viewer.verify(dict(zip(streams, vector, strict=True)))
            got.append(vector)
        expect(set(got) == wanted and len(got) == len(wanted), "missing rooted minimizer")
        counts.update(games=1, optima=len(wanted), refinements=len(rounds) - 1)
    return counts


if __name__ == "__main__":
    print(json.dumps(dict(cuts=networks(), rooted=rooted()), sort_keys=True))
