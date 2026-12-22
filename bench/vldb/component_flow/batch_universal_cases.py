"""The old d-only rule, both new endpoints, and full saturation."""

from itertools import product

from .batch import Cost, Oracle, direct
from .batch_cap import Capacity, fan
from .batch_cases import identical
from .batch_edge import intersections
from .batch_edge_cases import plan
from .batch_padding import policy as exact
from .batch_padding_cases import pulsed
from .batch_universal import policy, select
from .validate import prove

NAMES = ("largest", "exact", "low", "high")


def schedules(base, d, choice):
    low, high = choice.thresholds
    return {
        "largest": base.augment(d).greedy(),
        "exact": exact(base, d, choice.scalars),
        "low": policy(base, d, low, choice.scalars),
        "high": policy(base, d, high, choice.scalars),
    }


def evaluate(data, base, d, cuts, comparison, price):
    offline = Oracle(base, data)
    best, solution = offline.optimum()
    optimum = direct(base, data, solution)
    aligned = direct(base, data, comparison)
    prove(not optimum.supported and optimum.total == best <= aligned.total, "reference optimum")
    prove(aligned == offline.cost(comparison), "aligned scan")
    online = Oracle(base.augment(d), data)
    costs = {}
    for name, schedule in cuts.items():
        costs[name] = direct(online.lanes, data, schedule)
        prove(costs[name] == online.cost(schedule), "learner scan")
    prove(max(costs[n].total for n in ("low", "high")) <= price * best, "threshold limit")
    return optimum, aligned, costs


def scans(h, k, d):
    decision = select(h, k, d)
    prove(decision.rules == ("onset",), "wrong finite panel")
    first, end = h - 2, 2 * h - 2
    fanout = fan(h, 3 * h, h - 1)
    comparison = plan(fanout.n, [(first, end)])
    for j in range(decision.scalars + 2):
        base = Capacity(fanout.ready, h, 16, fanout.budget + j * 8)
        cuts = schedules(base, d, decision)
        yield "cuts", (h, k, d, j), cuts
        for q, terminal, target in product((2, 8), (False, True), (*NAMES, "identical")):
            if target == "identical":
                data = identical(base.n, (h, h + 1), k, q, terminal)
            else:
                data = pulsed(base.n, k, first, end, cuts[target], q, terminal)
            best, ref, bills = evaluate(data, base, d, cuts, comparison, decision.price)
            if target != "identical":
                parts = intersections(cuts[target], first, end)
                n = len(parts)
                a = sum(hi - lo == 1 for lo, hi in parts)
                move = (2 * n - a) * q - (n - a) - 1 - n * terminal
                prove(bills[target] == Cost(base.n + move, k * q * n, False), "shifted charge")
                prove(ref == Cost(base.n + q * n, k * q, False), "aligned charge")
            yield "scan", (h, k, d, j, q, terminal, target), (best, ref, bills)
