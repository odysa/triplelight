"""Worst cases and prefix-token accounting for the streaming relay repair."""
from collections import Counter
from fractions import Fraction
from itertools import product
import json

from ..oracle.graph import Cursor, Graph, offline
from .exhaustive import DEMANDS
from .guards import exact
from .relay import RESIDUAL, run
from .relay_cases import binary, dense, fan, hidden
from .relay_cover import cover


def _domains(rows):
    return tuple(sorted({pair[i] for pair in rows}) for i in range(2))


def gap(kind, n):
    if kind == "fan":
        graph, rows = fan(n)
        ordinary, head, arrival, cost = n+7, 7, 5, 2*n+4
    elif kind == "binary":
        graph, rows = binary(n)
        ordinary, head, arrival, cost = 2**n+8*n-8, 4*n+1, 4*n-1, 2**(n+1)+8*n-8
    elif kind in ("dense", "decoy"):
        decoy = int(kind == "decoy")
        graph, rows = dense(n, decoy=bool(decoy))
        ordinary, head, arrival = n*n+3*n+14+decoy, 11+2*decoy, 9+decoy
        cost = 2*(n*n+2*n+6)
    else:
        raise ValueError("unknown gap family")
    fixes = {}
    for rule, expected in (("head", head), ("arrival", arrival)):
        plan = exact(graph, rows, True, False, meeting=True, guard="none", relay=rule)
        if (plan.cost, plan.direct) != (expected, ordinary):
            raise ArithmeticError("expected exact gap costs", kind, n, rule, plan)
        result = cover(graph, iter(rows), True, False, _domains(rows), contact=rule)
        if (result.positive != 2 or result.width > 3
                or not result.dual <= plan.cost <= result.cost):
            raise ArithmeticError("invalid synchronous repair")
        fixes[rule] = result.cost
    paired, answers = run(graph, rows, True, False, "relay-meeting")
    fixed, assisted = run(graph, rows, True, False, "assist-meeting")
    if not all(answers.values()) or assisted != answers or paired.events != cost or paired.relayed:
        raise ArithmeticError("expected relay separation")
    if kind == "dense" and (fixes != {"head": 24, "arrival": 20} or fixed.events != 28):
        raise ArithmeticError("unexpected dense repair")
    if kind == "decoy" and fixed.events != 2*n*n+6*n+18:
        raise ArithmeticError("unexpected decoy cost")
    return dict(kind=kind, size=n, vertices=len(graph.nodes), ordinary=ordinary, head=head,
                arrival=arrival, relay=paired.events, assist=fixed.events, repair=fixes)


def _read(root, adj, length):
    cursor = Cursor(root, adj)
    return tuple(cursor.step() for _ in range(length))


def blind(d, length):
    """Check indistinguishability literally, and both optimum formulas for every winner."""
    fee = 2*length+1
    expected = None
    head = arrival = 0
    measured = Counter()
    for winner in range(d):
        g, rows = hidden(d, length, winner)
        s, t = rows[-1]
        (_, z) = rows[0]
        prefixes = [_read(s, g.forward, d*fee), _read(t, g.reverse, d*fee),
                    _read(z, g.reverse, 1)]
        for j, (h, _) in enumerate(rows[:-1]):
            prefix = _read(h, g.forward, fee)
            if (prefix[-1] == t) != (j == winner):
                raise ArithmeticError("wrong private terminal")
            prefixes.append(prefix[:-1])
        if expected is not None and expected != prefixes:
            raise ArithmeticError("winner revealed prematurely")
        expected = prefixes
        for rule, value in (("head", fee+d+2+2*winner), ("arrival", fee+winner+2)):
            plan = exact(g, rows, True, False, meeting=True, guard="union", relay=rule)
            if plan.cost != value:
                raise ArithmeticError("hidden-chain optimum disagrees")
            paid = cover(g, iter(rows), True, False, _domains(rows), contact=rule)
            if (paid.positive != 1 or paid.width > d+2
                    or not paid.dual <= value <= paid.cost):
                raise ArithmeticError("invalid hidden-chain schedule")
            measured[rule] += paid.cost
            head += value if rule == "head" else 0
            arrival += value if rule == "arrival" else 0

    lower = d*(d+1)*fee//2
    if min(measured.values()) < lower:
        raise ArithmeticError("hidden-chain lower bound contradicted")
    return dict(d=d, length=length, summed_minimum_search=lower,
                head_opt_sum=head, arrival_opt_sum=arrival, repair_sum=dict(measured),
                head_ratio_lower=str(Fraction(lower, head)),
                arrival_ratio_lower=str(Fraction(lower, arrival)))


def weights(role, root, rank):
    return 1+(3*root+rank+(role == "r")) % 5


def inspect(graph, rows, plus, inverse, meeting, rule, guards, prices, optimum, truth):
    """The same online stream must answer repetitions without paying twice."""
    bids, seen = Counter(), []
    deployed = optimum.lengths

    def check(delta, tokens):
        if not any(k <= deployed[role, vertex] for role, vertex, k in tokens):
            raise ArithmeticError("a row misses the exact unit-cost proof")
        for token in tokens:
            bids[token] += delta
            if bids[token] > (prices(*token) if prices else 1):
                raise ArithmeticError("overloaded prefix token")

    def record(s, t, value):
        if value != truth[s, t]:
            raise ArithmeticError("incorrect answer")
        seen.append((s, t))

    active = [p for p in rows if graph.free(*p, plus) is None]
    stream = rows + list(reversed(rows))
    receipt = cover(graph, iter(stream), plus, inverse, _domains(active), contact=rule,
                    meeting=meeting, guards=guards, tariff=prices, answer=record, charge=check)
    if seen != stream or receipt.requests != len(stream) or sum(bids.values()) != receipt.bids:
        raise ArithmeticError("incorrect charges or output order")
    if not prices and not receipt.dual <= optimum.cost <= receipt.cost:
        raise ArithmeticError("primal or dual contradiction")
    return receipt


def exhaustive():
    arcs = list(product(range(3), repeat=2))
    profiles = replays = repairs = width = 0
    for mask in range(1 << len(arcs)):
        g = Graph(range(3), [a for i, a in enumerate(arcs) if mask >> i & 1])
        for inv, plus in product((False, True), repeat=2):
            truth = offline(g, DEMANDS, plus, inv).decisions
            for mode in RESIDUAL:
                counters, results = run(g, DEMANDS, plus, inv, mode)
                if results != truth or counters.events != 2*counters.rounds:
                    raise ArithmeticError("relay reachability mismatch")
                replays += 1
            for rule, guards, meet in product(("head", "arrival"), (False, True), (False, True)):
                opt = exact(g, DEMANDS, plus, inv, meeting=meet, relay=rule,
                            guard="union" if guards else "none")
                profiles += 1
                for prices in (None, weights):
                    check = inspect(g, DEMANDS, plus, inv, meet, rule, guards, prices, opt, truth)
                    width = max(width, check.width)
                    repairs += 1
    return dict(exact=profiles, replays=replays, repairs=repairs, max_width=width)


def audit():
    scales = dict(fan=(4, 16, 256), binary=(2, 4, 8, 12), dense=(2, 8, 32, 128), decoy=(2, 8, 32, 128))
    return dict(gaps=[gap(kind, n) for kind, values in scales.items() for n in values],
                hidden=[blind(d, d*d) for d in (2, 4, 8, 16)], exhaustive=exhaustive())


if __name__ == "__main__":
    print(json.dumps(audit(), indent=2, sort_keys=True))
