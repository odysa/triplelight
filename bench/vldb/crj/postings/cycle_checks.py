"""Certify online component steps against exhaustive prefix plans and all orders."""
from collections import Counter
from itertools import product
import json

from ..oracle.graph import Graph, offline
from .cycles import RULES, simulate
from .sign_checks import both_axes, common, ring
from .signs import Problem
from .sink_checks import orders


def hidden_exit(m):
    if m < 3:
        raise ValueError("need at least three distractions")
    s, q, t = m+1, m+2, m+3
    edges = [(s, q), (q, s), (q, t)]
    edges.extend((i, t) for i in range(1, m+1))
    edges.extend((s, i+t) for i in range(1, m+1))
    return Graph(range(1, t+m+1), edges), [(s, t), (q, t)]


def check(graph, rows, plus, inverse, width):
    expected = offline(graph, rows, plus, inverse).decisions
    problem = Problem(graph, rows, plus, inverse, width)
    opt, vectors = problem.optimize()
    pure, original, _, mixed = opt["chronology"]
    plans = [plan for _, plan in orders(graph, rows, plus, inverse, width)]
    if original != min(plan.cost for plan in plans):
        raise ArithmeticError("chronological optimum differs from all orders")
    results = {}
    for rule in RULES:
        lengths = dict.fromkeys(problem.profiles, 0)
        charges = []

        def audit(selected):
            for key in selected:
                lengths[key] += 1

        def charge(_, tokens):
            charges.append(tokens)

        kwargs = {} if rule == "priced" else dict(charge=charge)
        c, actual = simulate(graph, rows, plus, inverse, width, rule, audit=audit, **kwargs)
        u, e, done = problem.inspect(lengths)
        mode = {"transfer": "component", "descent": "simultaneous"}.get(rule, "coupled")
        if (actual != expected or mode not in done or e != c["events"]
                or u < pure or e < opt[mode][1] or 4*u+e < opt[mode][3]):
            raise ArithmeticError("cursor prefixes do not prove all demands")
        if rule == "priced":
            if c["dual"] > mixed or c["items"] != u or c["paid"] != 4*u+e:
                raise ArithmeticError("mixed price invariant failed")
        else:
            full = c["full_rounds"]
            tokens = [t for r in charges for t in r]
            if (len(charges) != full or full > original or len(set(tokens)) != len(tokens)
                    or len(tokens)+2*c["anchors"] != e or (rule != "anchor" and e > c["max_roots"]*full)):
                raise ArithmeticError("miscounted full rows or anchor budget")
            for group in charges:
                for plan in plans:
                    if not any((plan.forward if role == "f" else plan.reverse)[root] >= k
                               for role, root, k in group):
                        raise ArithmeticError("a full round missed a chronological certificate")
        results[rule] = c
    return results, vectors


def tiny(n, rows, *, fixed=(), arcs=None):
    arcs = list(product(range(n), repeat=2)) if arcs is None else arcs
    stats = Counter()
    for mask in range(1 << len(arcs)):
        graph = Graph(range(n), [*fixed, *(e for i, e in enumerate(arcs) if mask >> i & 1)])
        for plus, inverse, width in product((False, True), (False, True), (1, 4)):
            requests = [(t, s) for s, t in rows] if fixed and inverse else rows
            results, vectors = check(graph, requests, plus, inverse, width)
            stats.update(cases=1, schedules=len(results), vectors=vectors)
            for c in results.values():
                for key in ("anchors", "unions", "transfer_no", "transfer_yes", "descent_groups", "descent_no"):
                    stats[key] += c[key]
    return dict(stats)


def audit():
    samples = {}
    for name, (graph, rows) in (("common", common(1, 1)), ("ring", ring(2, 1)),
                                ("joint", both_axes()), ("exit", hidden_exit(3))):
        counts, vectors = check(graph, rows, True, False, 4)
        samples[name] = dict(vectors=vectors, events={k: v["events"] for k, v in counts.items()})
    # The unconstrained small graphs rarely need a live cycle. Force
    # two mutual first contacts while the reverse posting stays open.
    linked = tiny(6, [(2, 5), (3, 5)], fixed=[(2, 3), (3, 2), (0, 5), (1, 5)],
                  arcs=[(2, 4), (3, 4), (2, 5), (3, 5), (4, 5), (5, 2), (3, 3)])
    return dict(samples=samples, linked=linked,
                shared=tiny(3, [(0, 2), (1, 2)]),
                diagonal=tiny(2, [(0, 0), (1, 1)]))


if __name__ == "__main__":
    print(json.dumps(audit(), indent=2, sort_keys=True))
