"""Genuine rooted FIFO examples, including controlled nonuniform price ties."""

from itertools import permutations, product
from random import Random

from brute import Graph, trace
from inspect_price import Inspector
from bench.vldb.crj.prefixes.flow import verify

import chain
from weighted import rooted_trade
from cuts import charges, direct, require
from agreement import agree, unpaid


class Inspected(Inspector):
    """Retain each distinct optimistic network before its inspector is advanced."""

    def __init__(self, graph, tape, old):
        super().__init__(graph, tape, old, None)
        self.snapshots = []

    def materialize(self):
        net = super().materialize()
        self.snapshots.append((net, {root: p.cursor.length for root, p in self.profiles.items()}))
        return net


def refinements(view, history, prices, counts):
    previous = None
    pending = None
    for (net, examined), step in zip(view.snapshots, history, strict=True):
        if pending is not None:
            require(
                {k for k, n in examined.items() if n > previous[k]} == pending,
                "wrong inspection frontier",
            )
        face, affine = chain.solve(net, prices, verify)
        require(
            sum(w * v for v, (_, w) in zip(affine.origin, prices, strict=True)) == step["lower"],
            "wrong intermediate bound",
        )
        pending = face.pending(net, examined)
        canonical = {k for k, n in face.lengths(net, 0).items() if n > examined[k]}
        require(canonical <= pending and len(pending) == step["pending"], "wrong optimistic ties")
        counts["alternate_pending"] += len(pending - canonical)
        counts["canonical_already_finished"] += int(bool(pending) and not canonical)
        previous = examined
    require(pending == set(), "incomplete optimal inspection")
    counts["refinements"] += len(history) - 1


def full_reference(paper, edges, keys, prices, streams, wanted):
    """Separate fully inspected one-sided BFS from the lazy inspector."""
    net = paper.rooted(edges, keys)
    face, affine = chain.solve(net, prices, verify)
    obtained = {}
    for mask in paper.closed(face):
        plan = face.lengths(net, mask)
        lengths = tuple(plan[k] for k in streams)
        paid = affine.totals(1, paper.bits(mask, len(face.requires)))
        obtained[lengths] = paid
    require(obtained == wanted, "complete rooted reference versus direct enumeration")
    return net


def exercise(
    raw,
    paper,
    counts,
    edges,
    keys,
    weights,
    *,
    exhaust=False,
    reverse=False,
    inverse=False,
    meeting=True,
    negative=True,
    certify=None,
):
    if reverse:
        edges = [(t, s) for s, t in edges]
        keys = [(t, s) for s, t in keys]
    physical = [(v, u) for u, v in edges] if inverse else edges
    vertices = {v for pair in edges + keys for v in pair}
    streams, tape, old, spans, constraints = trace(physical, keys, True, inverse, meeting)
    view = Inspected(Graph(vertices, physical), tape, old)
    width = max(sum(role == k for role, _ in streams) for k in "fr")
    ranks = tuple(range(1, len(weights))) + (width,)
    require(len(weights) <= width, "price wider than stream family")
    prices = tuple(zip(ranks, weights, strict=True))
    optimum, wanted, floors = direct(streams, spans, constraints, prices, exhaust, counts)
    net, tap, history = raw.expose(view, prices, verify, optimum)
    refinements(view, history, prices, counts)
    complete = None
    if negative or not meeting:
        complete = full_reference(paper, edges, keys, prices, streams, wanted)
        counts["complete_rooted"] += 1
    labels, rank, face, plans = agree(paper, net, tap, prices, optimum, streams, wanted, view, counts)
    counts.update(games=1, inverse=int(inverse), meeting=int(meeting))
    if certify is not None:
        certify(prices, optimum, floors, wanted, streams, net, labels, complete)
    return rank, (net, labels, face, plans, streams)


def products(test):
    # One complete family has 6^2 * 10 * 4^3 * 2 * 8 assignments per instance.
    family = [(2, 3, [9]), (3, 1, [1, 7])]
    for mask in range(4):
        arrows = [(i, 1 - i) for i in (0, 1) if mask >> i & 1]
        rank, _ = test(
            *rooted_trade(family, arrows),
            (1, 1, 1),
            exhaust=True,
            reverse=bool(mask & 2),
            inverse=bool(mask & 1),
            meeting=bool(mask & 1),
        )
        require(rank == (1 if mask == 3 else 2), "four implication subsets")
    # Independent positive demand. The joining path can settle in the interior.
    for meeting, swap, flip in product((False, True), repeat=3):
        edges, keys = rooted_trade(family[:1], [])
        edges += [(20, 21), (21, 22)]
        keys += [(20, 22)]
        rank, (_, _, _, plans, _) = test(
            edges,
            keys,
            (1, 1, 1),
            exhaust=True,
            reverse=swap,
            inverse=flip,
            meeting=meeting,
            negative=False,
        )
        require(rank == 1, "mixed demand example")
        for plan in plans.values():
            left, right = (22, 20) if swap else (20, 22)
            take = plan["f", left], plan["r", right]
            require(take == (1, 1) if meeting else take in {(3, 0), (0, 3)}, "wrong positive split")


def implications(test):
    # All directed dependencies among three tied blocks, including cycles.
    family = [(2, 3, [9]), (2, 9, [19]), (3, 1, [1, 7])]
    arrows = list(permutations(range(3), 2))
    for mask in range(1 << len(arrows)):
        links = [edge for i, edge in enumerate(arrows) if mask >> i & 1]
        rank, _ = test(*rooted_trade(family, links), (1, 1, 1))
        require(rank > 0, "lost every move in dependency family")


def weighted_pairs(test):
    rng = Random(338)
    for i in range(128):
        weights = tuple(rng.choice((1, 3)) for _ in range(3))
        total = sum(weights)
        groups = []
        for m in (2, rng.choice((3, 4))):
            common = total * rng.choice((1, 3))
            price = sum(w * min(m, k) for k, w in zip((1, 2, m), weights, strict=True))
            amount = 2 * m + common * price // total
            if amount % 2:
                lengths = [amount]
            else:
                split = 2 * rng.randrange(amount // 2) + 1
                lengths = [split, amount - split]
            groups.append((m, common, lengths))
        links = rng.choice(([], [(0, 1)], [(1, 0)], [(0, 1), (1, 0)]))
        edges, keys = rooted_trade(groups, links)
        # Relabel vertices and change acquisition order without changing the workload.
        vertices = sorted({v for pair in edges + keys for v in pair})
        permutation = vertices.copy()
        rng.shuffle(permutation)
        remap = dict(zip(vertices, permutation, strict=True))

        def rewrite(seq):
            rng.shuffle(seq)
            return [(remap[u], remap[v]) for u, v in seq]

        rank, _ = test(
            rewrite(edges),
            rewrite(keys),
            weights,
            reverse=bool(i & 1),
            inverse=bool(i & 2),
            meeting=bool(i & 4),
        )
        require(rank == (1 if len(links) == 2 else 2), "weighted switch dimension")


def random_graphs(test):
    rng = Random(381)
    for i in range(128):
        edges = [(u, v) for u, v in product(range(3), repeat=2) if rng.randrange(2)]
        left, right = rng.sample(range(3), 2), rng.sample(range(3), 2)
        keys = [
            (u, v)
            for a, u in enumerate(left)
            for b, v in enumerate(right)
            if a == b or rng.randrange(2)
        ]
        test(
            edges,
            keys,
            (rng.randint(1, 3), rng.randint(1, 3)),
            exhaust=True,
            inverse=bool(i & 1),
            meeting=bool(i & 2),
            negative=False,
        )


def witnesses(test):
    # Fourth paid coordinate. The three unit switch directions must be independent.
    rank, (_, _, _, plans, streams) = test(
        *rooted_trade([(2, 5, [13]), (3, 5, [1, 17]), (4, 5, [1, 21])], []), (1, 1, 1, 2)
    )
    require(rank == 3 and len(plans) == 8, "rank three")
    actual = sorted(
        charges(streams, tuple(plan[k] for k in streams), (1, 2, 3, 9)) for plan in plans.values()
    )
    # Two independently coverable blocks and one forced source share the same hub.
    edges = [(i, 7) for i in range(7)]
    for src in (8, 11, 14, 17):
        edges.extend([(src, src + 1), (src + 1, src + 2)])
    keys = [(0, 10), (1, 13), (2, 13), *((i, j) for i in range(3, 7) for j in (16, 19))]
    rank, game = test(edges, keys, (1, 1))
    require(rank == 1, "endpoint prices still change")
    return dict(four_paid_caps=actual, unpaid_counterexample=unpaid(*game))
