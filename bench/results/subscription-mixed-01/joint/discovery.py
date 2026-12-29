"""Restricted search from the old witness. Retain rejected exchanges."""

from collections import defaultdict
from itertools import product

from bounds import Objective
from geometry import Marginals
from inventory import Model
from strong import A, B, lift


def moves(case, z, pair):
    obj = Objective(case, z)
    graph = defaultdict(list)
    for (i, j), q in obj.quad.items():
        graph[i].append((j, q))
        graph[j].append((i, q))
    moves = defaultdict(list)
    for h, (_, chosen) in enumerate(pair):
        for i in case.edge:
            if obj.linear[i] + sum(q for j, q in graph[i] if j in chosen):
                continue
            paid = tuple(t for t in z if t in case.span(i))
            direction = -1 if i in chosen else 1
            moves[direction, paid].append((h, i))
    return moves


def rediscover(case, z, pair):
    labels = moves(case, z, pair)
    reached = []
    attempts = []
    for (sign, paid), droppable in sorted(labels.items()):
        if sign != -1:
            continue
        for u, v in product(droppable, labels.get((1, paid), [])):
            new = [(a, set(ids)) for a, ids in pair]
            new[u[0]][1].remove(u[1])
            new[v[0]][1].add(v[1])
            (x, vl), (y, vr) = [case.price(ids) for _, ids in new]
            bad = [
                i for i, (a, b) in enumerate(zip(vl, vr, strict=True)) if a + b > 128
            ]
            item = dict(drop=u, add=v, total=x + y, over=bad)
            attempts.append(item)
            if x + y != 3898 or bad:
                continue
            m = Model(case, new)
            h = Marginals(m)
            checks = []
            for a, b in product(A, B):
                allowed = m.all
                for t, support in enumerate(m.allow):
                    if t != a and t != b:
                        allowed &= support
                checks.append(h.check(allowed))
            item["maximal_checks"] = checks
            if all(checks):
                reached.append(new)
    assert reached == [lift(pair)]
    return attempts
