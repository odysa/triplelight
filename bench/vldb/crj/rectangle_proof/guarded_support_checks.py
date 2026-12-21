"""Independent prefix, candidate pressure and distinguishability checks."""
from collections import Counter
from itertools import combinations, permutations, product
import json
from math import comb
from random import Random

from .guarded_bridge_checks import bound
from .guarded_graph import RoleGraph, Slot, fixture
from .guarded_scan import Tape
from .guarded_support import Support


def _service(q, b, *, sparse=True):
    # Use sparse ordinals. A second slot must not be mistaken for another class.
    tapes = {j: Tape(j) for j in range(q)}
    classes = {j: [Slot(1+j, j, 2*j), Slot(1+q+j, j, 2*j+1)]
               if sparse else [Slot(1+j, j, j)] for j in tapes}
    mask = 0
    for j in tapes:
        mask ^= classes[j][0].rank
    return Support("sketch", tapes, classes, mask, budget=b)


def _append(service, j, v):
    tape = service.tapes[j]
    if v in tape.seen:
        raise ValueError("duplicate incidence")
    tape.seen[v] = None
    service.insert(tape, v)


def _check(order, q, b, values, *, fast=False):
    service = _service(q, b)
    support = {v: set() for v in values}
    for j, v in order:
        _append(service, j, v)
        support[v].add(j)
        for u in (v,) if fast else values:
            want = None
            if len(support[u]) >= q-b:
                want = tuple(2*k for k in range(q) if k not in support[u])
            if service.holes(u) != want:
                raise ArithmeticError(("missing owner", j, v, u, want))
        if not fast:
            bound(service)
    bound(service)
    return service


def exhaustive():
    total = Counter()
    for q, n in ((2, 3), (3, 2), (4, 2)):
        values = range(1, n+1)
        for order in permutations(product(range(q), values)):
            for b in range(1, min(2, q-1)+1):
                service = _check(order, q, b, values)
                total.update(orders=1, prefixes=q*n, queries=q*n*n)
                total["cancellations"] += service.s["cancellations"]
    return total


def pressure():
    rng = Random(73)
    cases = []
    for q in (9, 32, 127, 384):
        for b in (1, 2):
            for pattern in ("private", "before", "after", "mixed"):
                # Every private label is unique. Hot labels are withheld from
                # different classes and land on opposite sides of qualification.
                cold = [(j, 100+j*8+k) for j in range(q) for k in range(8)]
                hot = [(j, v) for v in range(1, 15) for j in range(q)
                       if (j+v) % q >= v % 5]
                if pattern == "private":
                    stream = cold
                elif pattern == "after":
                    stream = cold+hot
                else:
                    stream = hot+cold
                    if pattern == "mixed":
                        rng.shuffle(stream)
                values = {v for _, v in stream}
                service = _check(stream, q, b, values, fast=True)
                s = service.s
                cases.append(dict(pattern=pattern, q=q, b=b, step_count=len(stream),
                                  distinct=len(values), **s))
    return cases


def states(q=4, width=5, m=3):
    counts = {}
    labels = range(1, width+1)
    targets = [3*width+1+j for j in range(q)]
    # Marker edges give every label a distinct S class and every target
    # a distinct O class for every choice of support.
    fixed = [(i, i+width) for i in labels]
    fixed.extend((3*width+1+q+j, t) for j, t in enumerate(targets))
    for b in (1, 2):
        outputs = set()
        for active in combinations(labels, m):
            for omissions in product(combinations(range(q), b), repeat=m):
                missing = dict(zip(active, omissions))
                edges = [(v, t) for j, t in enumerate(targets)
                         for v in active if j not in missing[v]]
                graph, _, _ = fixture([*fixed, *edges], [], [])
                roles = RoleGraph(graph, "Marks")
                detector = _service(q, b, sparse=False)
                for j, t in enumerate(targets):
                    tape = roles.stream(1, roles.role(1, t))
                    for v in active:
                        if j not in missing[v]:
                            if next(tape) != (v, v, False):
                                raise ArithmeticError("changed terminal role or missing mark")
                            _append(detector, j, v)
                output = tuple(detector.holes(v) for v in labels)
                if output != tuple(missing.get(v) for v in labels):
                    raise ArithmeticError("incorrect class ranks")
                outputs.add(output)
        if len(outputs) != comb(width, m)*comb(q, b)**m:
            raise ArithmeticError("undistinguished family")
        counts[str(b)] = len(outputs)
    return counts


def one_pass(q=5, width=6, m=3):
    total = 0
    for a, b in combinations(combinations(range(1, width+1), m), 2):
        probe = min(set(a) ^ set(b))
        for k in (1, 2):
            answers = []
            for source in (a, b):
                trial = _service(q, k)
                for v in source:
                    _append(trial, 0, v)
                for j in range(1, q-k):
                    _append(trial, j, probe)
                answers.append(trial.holes(probe))
            if answers[0] == answers[1]:
                raise ArithmeticError("common suffix did not separate")
            total += 1
    return total


if __name__ == "__main__":
    print(json.dumps(dict(exhaustive=exhaustive(), pressure=pressure(), states=states(),
                          one_pass=one_pass()), sort_keys=True, indent=2))
