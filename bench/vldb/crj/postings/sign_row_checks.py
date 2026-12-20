"""Verify the maximal prefix vector avoiding each offered sign row."""
from collections import Counter
from itertools import product
import json

from ..oracle.graph import Graph
from .cycle_checks import hidden_exit
from .cycles import simulate
from .relay import run as relay
from .sign_checks import both_axes, common, ring
from .sign_rows import solve
from .signs import MODELS, PRICES, Problem


def retired(k, m, *, stale=False):
    if k < 1 or m < 1:
        raise ValueError("nonempty stars and private leaves required")
    s, t, x = 0, k+1, 2*k+2
    neighbors = [(s+i, t+i) for i in range(k+1)]
    edges = []
    for q, v in neighbors[1:]:
        edges.extend([(s, q), (q, s), (t, v), (v, t)])
    fresh = x+1
    for q, v in neighbors:
        for _ in range(m):
            edges.extend([(q, fresh), (fresh+1, v)])
            fresh += 2
    full = (k+1)*(2*m+1)+2*k
    edges.extend((x, v) for v in range(fresh, fresh+full))
    fresh += full
    rows = [(x, t), *neighbors]
    decoy = 0
    if stale:
        a, b = fresh, fresh+1
        fresh += 2
        degree = full//2+1
        decoy = 2*degree+1
        for _ in range(degree):
            edges.extend([(a, fresh), (fresh+1, b)])
            fresh += 2
        rows.insert(0, (a, b))
    return Graph(range(fresh), edges), rows, full, decoy


def prices(k, full, decoy):
    result = {}
    for mode in MODELS:
        def marginal(a, b):
            if mode in ("component", "coupled"):
                return min(b*full, 2*a+3*b)
            if mode in ("one_way", "combined"):
                return min(b*full, a+b)
            return b*full
        result[mode] = [(a+b)*(full+decoy) + k*marginal(a, b) for a, b in PRICES]
    return result


def check(graph, rows, plus, inverse, width, expected=None, *, cover=True):
    problem = Problem(graph, rows, plus, inverse, width)
    opt = problem.optimize()[0] if expected is None else expected
    full = {key: len(profile)-1 for key, profile in problem.profiles.items()}
    schedules = {}
    for mode in MODELS:
        def certify(frozen):
            # Any vector avoiding the next offered deliveries is bounded
            # by this one. Hence even the cheapest feasible plan must hit.
            if mode in problem.inspect(full | frozen)[2]:
                raise ArithmeticError("a stronger proof escaped the row")

        trials = []
        for (a, b), optimum in zip(PRICES, opt[mode], strict=True):
            c, lengths, answers = solve(graph, rows, plus, inverse, width, mode, a, b,
                                        audit=certify, cover=cover)
            u, e, done = problem.inspect(lengths)
            yes = sum(problem.index[p] for p, v in answers.items() if v)
            if (yes != problem.yes or set(answers) != set(rows) or mode not in done
                    or (u, e) != (c["items"], c["events"]) or c["paid"] != a*u+b*e
                    or not c["dual"] <= optimum <= c["paid"] <= c["max_roles"]*c["dual"]):
                raise ArithmeticError("unsupported sign price")
            trials.append(c)
        schedules[mode] = trials
    return schedules


def retired_case(k, m, stale):
    graph, rows, full, decoy = retired(k, m, stale=stale)
    opt = prices(k, full, decoy)
    schedules = check(graph, rows, True, False, k, opt)
    model = Problem(graph, rows, True, False, k)
    if k == m == 1 and not stale and model.optimize()[0] != opt:
        raise ArithmeticError("retired-center price formula failed")
    component = schedules["coupled"][1]
    broad = check(graph, rows, True, False, k, opt, cover=False)["coupled"][1]
    # Reach every child of the two stars from an exhausted center.
    # Its counterpart's seed posting is the only new return path.
    center = rows[int(stale)+1]
    p = dict.fromkeys(model.profiles, 1)
    p["r", center[1]], p["f", center[0]] = full, k
    p["f", rows[int(stale)][0]] = 0
    if stale:
        p["f", rows[0][0]], p["r", rows[0][1]] = 0, decoy
    u, e, done = model.inspect(p)
    c, answers = simulate(graph, rows, True, False, k, "both")
    if (u != full+decoy+2*k or e != opt["component"][1] or "component" not in done or "chronology" in done
            or c["rounds"] != decoy+(k+1)*full or c["max_roots"] != 2 or any(answers.values())):
        raise ArithmeticError("retired-center separation failed")
    guards = {}
    for policy in ("closure-meeting", "frontier4", "frontier16", "cited4", "cited16"):
        old, verdicts = relay(graph, rows, True, False, policy)
        expected = c["events"] if stale else 2*full
        if verdicts != answers or old.events != expected or old.sealed != (0 if stale else k):
            raise ArithmeticError("unexpected closed-frontier behavior")
        guards[policy] = old.events
    def summary(v):
        return {key: v[key] for key in ("events", "items", "dual", "max_roles", "additional_offers")}

    return dict(width=k, leaves=m, exhaustion=full, decoy=decoy, full_rounds=c["rounds"],
                online=c["events"], prices=opt, guards=guards,
                all_windows=summary(broad), repaired=summary(component))


def both_growing():
    # Put the two private leaf IDs of child one before child two.
    # The first child's unfinished postings could both reveal a new
    # spoke to the second child. Either one suffices to block that arc.
    graph, rows, _, _ = retired(2, 1)
    swap = {2: 9, 9: 2, 5: 10, 10: 5}

    def relabel(pair):
        return tuple(swap.get(v, v) for v in pair)

    edges = [relabel((s, t)) for s, targets in graph.forward.items() for t in targets]
    g = Graph(graph.nodes, edges)
    requests = list(map(relabel, rows))
    p = Problem(g, requests, True, False, 4)
    maximum = {role: len(v)-1 for role, v in p.profiles.items()}

    def verify(frozen):
        if "coupled" in p.inspect(maximum | frozen)[2]:
            raise ArithmeticError("joint role cover missed an escape")

    sample = {}
    for option in (False, True):
        c, lengths, answers = solve(g, requests, True, False, 4, "coupled", 0, 1,
                                    cover=option, audit=verify)
        if any(answers.values()) or "coupled" not in p.inspect(lengths)[2]:
            raise ArithmeticError("joint cover changed the signs")
        sample["cover" if option else "all_windows"] = {
            k: c[k] for k in ("events", "max_roles", "joint_constraints", "joint_slots")}
    return sample


def audit():
    stats = Counter()
    samples = [(*both_axes(), 1), (*hidden_exit(3), 4), (*common(1, 1), 4),
               (*ring(2, 1), 1), (*ring(2, 1, chain=True), 4), (*retired(1, 1)[:2], 1)]
    optional = [(2, 4), (3, 4), (2, 5), (3, 5), (4, 5)]
    for mask in range(1 << len(optional)):
        edges = [(2, 3), (3, 2), (0, 5), (1, 5)]
        edges.extend(e for i, e in enumerate(optional) if mask >> i & 1)
        samples.extend((Graph(range(6), edges), [(2, 5), (3, 5)], width) for width in (1, 4))
    for graph, rows, width in samples:
        for plus, inverse in product((True, False), repeat=2):
            demands = [(v, u) for u, v in rows] if inverse else rows
            trials = check(graph, demands, plus, inverse, width)
            stats["instances"] += 1
            for series in trials.values():
                for c in series:
                    stats.update(schedules=1, maximal_checks=c["rounds"], extra_roles=c["additional_offers"])
    return dict(checks=dict(stats), joint=both_growing(), tariffs=PRICES, retired=[
        retired_case(1, 1, False), retired_case(1, 8, False), retired_case(4, 8, False),
        retired_case(4, 8, True)])


if __name__ == "__main__":
    print(json.dumps(audit(), indent=2, sort_keys=True))
