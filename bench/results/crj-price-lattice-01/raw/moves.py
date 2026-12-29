"""Integral moves among all optimal prefix plans at one positive cap price."""

from collections import Counter
from hashlib import sha256
import json

from residual import expect, flood


def chain(tap):
    """Contract the free residual graph. Number in the order of a maximal chain.

    Positive labels are unforced SCCs that include at least one purchase.
    Forced source/sink have labels -1/-2. A free, auxiliary-only component
    has no effect on a choice of prefixes.
    """
    g, cap, stop = tap.graph, tap.residual, tap.stop
    left = flood(g, cap, 0)
    right = flood(g, cap, 1, True)
    seen = bytearray(a or b for a, b in zip(left, right, strict=True))
    order = []
    for v in range(len(seen)):
        if seen[v]:
            continue
        seen[v] = 1
        stack = [(v, iter(g.edges[v]))]
        while stack:
            u, arcs = stack[-1]
            for i in arcs:
                z = g.to[i]
                if cap[i] and not seen[z]:
                    seen[z] = 1
                    stack.append((z, iter(g.edges[z])))
                    break
            else:
                order.append(u)
                stack.pop()

    rank = [0] * len(seen)
    components = 0
    for v in reversed(order):
        if rank[v]:
            continue
        components += 1
        rank[v] = components
        todo = [v]
        while todo:
            u = todo.pop()
            for i in g.edges[u]:
                z = g.to[i]
                if cap[i ^ 1] and not (left[z] or right[z] or rank[z]):
                    rank[z] = components
                    todo.append(z)
    for u in order:
        expect(rank[u] > 0, "unassigned free vertex")
        for i in g.edges[u]:
            z = g.to[i]
            if cap[i]:
                expect(left[z] or rank[u] <= rank[z], "non-topological quotient")
    selected = sorted(set(rank[:stop]) - {0}, reverse=True)
    mapping = {r: j + 1 for j, r in enumerate(selected)}
    labels = [-1 if left[v] else -2 if right[v] else mapping[rank[v]] for v in range(stop)]
    return labels, components, len(selected)


def ledger(net, labels, size, prices):
    """Collect exact cap increments without rescanning any prefix per move."""
    axes = [k for k, _ in prices]
    base = [0] * len(axes)
    moves = [[0] * len(axes) for _ in range(size)]
    for reverse, groups in enumerate(net.groups):
        for owners, copies in groups.items():
            active = sum((labels[v] == -1) == bool(reverse) for v in owners)
            counts = Counter(labels[v] for v in owners if labels[v] > 0)
            for j, k in enumerate(axes):
                base[j] += copies * min(k, active)
            for c, qty in sorted(counts.items()):
                after = active + (qty if reverse else -qty)
                expect(0 <= after <= len(owners), "bad cell count")
                for j, k in enumerate(axes):
                    moves[c - 1][j] += copies * (min(k, after) - min(k, active))
                active = after
    weights = [w for _, w in prices]
    for increment in moves:
        expect(sum(x * w for x, w in zip(increment, weights, strict=True)) == 0,
               "nonzero change in supporting price")
    return tuple(base), tuple(map(tuple, moves))


def add(x, y):
    return tuple(a + b for a, b in zip(x, y, strict=True))


def vector(cost, prices, curve):
    return tuple(cost(curve, k) for k, _ in prices)


def compress(net, tap, prices, verifier, expected):
    from audit_price import cost, mix
    from capflow import histogram
    from inspect_price import commitment

    labels, components, n = chain(tap)
    base, moves = ledger(net, labels, n, prices)
    top = base
    for move in moves:
        top = add(top, move)
    anchors = []
    for end, wanted in ((0, base), (n, top)):
        lengths = {}
        for key, marks in net.marks.items():
            selected = [m for m, v in marks.items()
                        if (labels[v] == -1 or 0 < labels[v] <= end) == (key[0] == "r")]
            take = max(selected, default=0)
            expect(len(selected) == sum(m <= take for m in marks), "broken prefix")
            expect(take <= verifier.profiles[key].cursor.length, "unexamined prefix")
            lengths[key] = take
        verifier.verify(lengths)
        curve = histogram(net.streams, lengths)
        expect(mix(curve, prices) == expected, "different support endpoint")
        expect(vector(cost, prices, curve) == wanted, "wrong increment ledger")
        anchors.append(dict(plan=commitment(lengths), curve=curve))

    count = Counter(moves)
    stream = sha256()
    for row in [labels, *moves]:
        stream.update(json.dumps(row, separators=(",", ":")).encode() + b"\n")
    return dict(anchors=anchors, free=components, projected=n, nodes=len(labels),
                forced_source=labels.count(-1), forced_sink=labels.count(-2),
                joint_digest=stream.hexdigest(), changes=sorted(count.items()))


def verify_columns(net, tap, prices, wanted, order, seen):
    """Every minimum prefix on a tiny game must be the sum of its own selected moves."""
    labels, _, n = chain(tap)
    base, moves = ledger(net, labels, n, prices)
    reached = set()
    for v in wanted:
        choice = {}
        direct = Counter()
        for key, length in zip(order, v, strict=True):
            direct.update(net.streams[key][:length])
            for amt, node in net.marks[key].items():
                buy = amt <= length
                src = buy == (key[0] == "r")
                c = labels[node]
                if c < 0:
                    expect((c == -1) == src, "unfixed terminal")
                else:
                    expect(choice.setdefault(c, src) == src, "split component")
        want = tuple(sum(min(k, w) for w in direct.values()) for k, _ in prices)
        got = base
        for idx in range(1, n + 1):
            if choice[idx]:
                got = add(got, moves[idx - 1])
        expect(got == want, "bad affine reconstruction")
        if all(choice[i] == (i <= sum(choice.values())) for i in choice):
            reached.add(sum(choice.values()))
        seen["reconstructions"] += 1
    expect(len(reached) == n + 1, "chain misses an attainable prefix")
    seen["classes"] += n
    seen["effective"] += sum(any(m) for m in moves)
