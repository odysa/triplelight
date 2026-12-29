"""Relate the full residual implementation to the registered projected chain."""

from collections import Counter
from fractions import Fraction
from itertools import combinations_with_replacement
import json
from math import lcm
from pathlib import Path
from random import Random
import sys

HERE = Path(__file__).resolve().parent
RAW = HERE.parent / "raw"
GAME = HERE.parents[1] / "crj-price-game-01"
sys.path[:0] = [str(HERE), str(RAW), str(GAME), str(GAME.parents[2])]
from chain import Affine, SOURCE, SINK, _chain, basis, require, residual_face
from check import costs, random_network
from weighted import rooted_trade
from bench.vldb.crj.oracle.graph import Graph
from bench.vldb.crj.prefixes.flow import verify
from brute import trace
from inspect_price import Inspector
from moves import chain, compress, ledger
from residual import Capture
from resolve import expose
from inspect_slots import min_slots, summarize


def compare(net, tap, prices, totals):
    """Match components by their milestones, independent of tie ordering."""
    labels, count, projected = chain(tap)
    raw_base, raw_steps = ledger(net, labels, projected, prices)
    face = residual_face(tap.graph, tap.residual, tap.stop)
    caps = tuple(k for k, _ in prices)
    affine = _chain(net, face, caps)
    require(count == len(face.requires), "different residual component counts")
    require(affine.origin == raw_base, "different origins")
    mapping = {SOURCE: -1, SINK: -2}
    for block, label in zip(face.blocks, labels, strict=True):
        require(mapping.setdefault(block, label) == label, "split component")
    require(len(mapping) == projected+2, "missing milestone component")
    require(set(mapping.values()) == {-2, -1, *range(1, projected+1)}, "different projection")
    for i, row in enumerate(affine.steps):
        if i in mapping:
            require(row == raw_steps[mapping[i]-1], "changed charged increment")
        else:
            require(not any(row), "charged auxiliary component")
    require(basis(raw_steps) == basis(affine.steps), "different lattices")
    totals.update(prices=1, components=count, projected=projected, effective=sum(map(any, raw_steps)))
    return face, affine


def synthetic():
    rng = Random(340)
    totals = Counter()
    for rep in range(90):
        r, net, _, _ = random_network(rng, rep)
        for prices in (((1, 1),), ((r, 1),), ((1, 1), (r, 1))):
            tap = Capture(net.next_node, verify)
            net.optimize(prices, tap)
            compare(net, tap, prices, totals)
    return totals


def check_draws(net, tap, prices, r, totals):
    """Compare all menus up to three draws with their nested projections."""
    caps = tuple(range(1, r+1))
    paid = {k for k, _ in prices}
    rows = {}
    for side in tap.finish().sides(256):
        mask = sum(1 << i for i, b in enumerate(side) if b)
        lengths = {key: max((n for n, v in marks.items() if bool(side[v]) == (key[0] == "r")),
                            default=0) for key, marks in net.marks.items()}
        require(mask not in rows, "duplicate projected cut")
        rows[mask] = costs(net.streams, lengths, caps)
    for draws in (1, 2, 3):
        for menu in combinations_with_replacement(rows, draws):
            heights = [sum((cut >> v) & 1 for cut in menu) for v in range(tap.stop)]
            nested = [sum(1 << i for i, h in enumerate(heights) if h >= level)
                      for level in range(1, draws+1)]
            require(all(mask in rows for mask in nested), "missing threshold cut")
            for k in caps:
                actual = sum(rows[mask][k-1] for mask in menu)
                sorted_cost = sum(rows[mask][k-1] for mask in nested)
                require(sorted_cost == actual if k in paid else sorted_cost <= actual,
                        "invalid threshold totals")
            totals.update(menus=1)
    totals.update(plans=len(rows))


def rooted():
    totals = Counter()
    for third in (False, True):
        groups = [(2, 3, [9]), (3, 3, [1, 11])]
        if third:
            groups.append((3, 9, [1, 23]))
        for dependencies in ([], [(0, 1)], [(1, 0)]):
            edges, pairs = rooted_trade(groups, dependencies)
            nodes = {v for pair in edges + pairs for v in pair}
            r = sum(m for m, _, _ in groups)
            prices = ((1, 1), (2, 1), (r, 1))
            minimum = 3 * sum(sum(private) for _, _, private in groups)
            for meeting in (False, True):
                _, tape, old, _, _ = trace(edges, pairs, True, False, meeting)
                viewer = Inspector(Graph(nodes, edges), tape, old, None)
                net, tap, history = expose(viewer, prices, verify, minimum)
                face, affine = compare(net, tap, prices, totals)
                require(len(basis(affine.steps)) == 2, "lost rank-two fixture")
                lengths = {k: p.cursor.length for k, p in viewer.profiles.items()}
                require(not face.pending(net, lengths), "unresolved purchase")
                data = compress(net, tap, prices, viewer, minimum)
                require(data["projected"] == len(groups), "wrong number of switches")
                check_draws(net, tap, prices, r, totals)
                totals.update(refinements=len(history)-1)
    return totals


def vector(curve, caps):
    return tuple(sum(min(k, m)*n for m, n in curve) for k in caps)


def preserved():
    """Recompute periods in full dimension from public increments and rational targets."""
    def read(path):
        return [json.loads(line) for line in path.read_bytes().splitlines()]

    def key(row):
        return row["id"], row["model"]

    games = read(GAME / "evidence.jsonl")
    rows = read(RAW / "faces.jsonl")
    short = read(RAW / "prefix.jsonl")
    slots = summarize(games, rows, short)
    require(slots == json.loads((RAW / "slots.json").read_bytes()), "registered slot report")
    archive = {key(row): row for row in games}
    saved = {(row["batch"], row["model"]): row for row in slots}
    totals = Counter()
    for row in rows:
        stats = row["chain"]
        caps = tuple(k for k, _ in row["prices"])
        origin, top = (vector(v["curve"], caps) for v in stats["anchors"])
        steps = tuple(tuple(delta) for delta, n in stats["changes"] for _ in range(n))
        require(len(steps) == stats["projected"], "lost zero or repeated moves")
        affine = Affine(origin, steps)
        require(affine.totals(1, [1]*len(steps)) == top, "incorrect endpoint")
        support = archive[key(row)]["concave"]["support"]
        plans = [(Fraction(p), vector(curve, caps)) for curve, p in support]
        target = tuple(sum(q*plan[j] for q, plan in plans) for j in range(len(caps)))
        period = affine.period(target)
        denominator = lcm(*(q.denominator for q in target))
        upper = lcm(*(q.denominator for q, _ in plans))
        # These columns encode generators. Individually they need not be plans.
        columns = [origin] + [tuple(x+y for x,y in zip(origin, step, strict=True))
                              for step in steps if any(step)]
        require((denominator, period) == min_slots(columns, target), "minor check failed")
        expected = saved[key(row)]
        require((denominator, period, upper) ==
                (expected["integer"], expected["lattice"], expected["sufficient"]), "slot mismatch")
        require(period == upper and upper % denominator == 0, "unclosed recorded case")
        totals.update(cases=1, earlier_enumeration=int(expected["enumerated"] is not None),
                      stronger=int(period > denominator), closed=int(period == upper))
    return totals


if __name__ == "__main__":
    result = dict(synthetic=synthetic(), rooted=rooted(), preserved=preserved())
    print(json.dumps(result, sort_keys=True, indent=2))
