"""Independent finite-state checks of the amortized bound and exact dynamic oracle."""

from collections import Counter
from itertools import product
from pathlib import Path
import importlib.util
import json
import sys


def module(name):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name(name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


online = module("policy")
if not __debug__:
    raise RuntimeError("run without -O")


def subsets(ids):
    seq = sorted(ids)
    return [
        frozenset(i for j, i in enumerate(seq) if mask >> j & 1) for mask in range(1 << len(seq))
    ]


def brute_cost(edges, ids, left, right, direct):
    # Independently compare every pair of endpoint sets. Pay directly for uncovered pairs.
    return min(
        sum(left[u] for u in a)
        + sum(right[v] for v in b)
        + sum(direct[i] for i in ids if edges[i][0] not in a and edges[i][1] not in b)
        for a in subsets({edges[i][0] for i in ids})
        for b in subsets({edges[i][1] for i in ids})
    )


def check_plan(plan, edges, ids, left, right, direct):
    x = plan.credit
    assert all(0 <= v <= (direct[i] if i in ids else 0) for i, v in enumerate(x))
    assert plan.singles == {
        i for i in ids if edges[i][0] not in plan.left and edges[i][1] not in plan.right
    }
    for j, price in enumerate((left, right)):
        for u in price:
            assert sum(x[i] for i in ids if edges[i][j] == u) <= price[u]
    primal = (
        sum(left[k] for k in plan.left)
        + sum(right[k] for k in plan.right)
        + sum(direct[i] for i in plan.singles)
    )
    assert sum(x) == primal == plan.cost == brute_cost(edges, ids, left, right, direct)


class Oracle:
    """Exact offline cache charges. Runtime exponential in the key universe."""

    def __init__(self, instance):
        self.p = instance
        self.universe = subsets(range(instance.n))
        self.caches = [s for s in self.universe if instance.fits(s)]
        self.d = max(
            [2]
            + [
                len(s)
                for s in self.universe
                if s not in self.caches and all(s - {i} in self.caches for i in s)
            ]
        )
        self.scale = instance.scale
        self.beta = self.scale * self.d + self.d - 1

    def phi(self, state, opt):
        return (
            (self.beta - self.scale - 1) * sum(map(abs, state))
            - sum(min(0, v) for v in state)
            + self.beta * sum(self.p.thresholds[i] - abs(state[i]) for i in opt)
        )

    def service(self, ids, prices):
        # Start residents all serve before releases. A final acquisition can
        # serve one request. Other transient builds are dominated by direct.
        rents = {s: brute_cost(self.p.edges, s, *prices) for s in subsets(ids)}
        return {
            (a, b): sum(self.p.b[i] for i in b - a) + rents[ids - a - b]
            for a in self.caches
            for b in self.caches
        }

    def retention(self, fees, stale):
        return {
            (a, b): sum(fees[i] for i in b)
            for a in self.caches
            for b in self.caches
            if b <= a - stale
        }

    def run(self, events):
        opt = {frozenset(): 0}
        state = self.p.empty
        paid = fresh = 0
        no_fees = True
        for fees, stale, ids, prices in events:
            for step in [self.retention(fees, stale), self.service(ids, prices)]:
                best = {}
                for (a, b), price in step.items():
                    if a in opt:
                        candidate = opt[a] + price
                        if b not in best or candidate < best[b]:
                            best[b] = candidate
                opt = best
            state, expense = self.p.maintain(state, fees, stale)
            visit = self.p.serve(state, ids, *prices)
            state = visit.state
            paid += expense + visit.cost
            fresh += brute_cost(self.p.edges, ids, *prices)
            no_fees = no_fees and not any(fees)
            assert all(
                self.scale * paid + self.phi(state, b) <= self.scale * self.beta * v
                for b, v in opt.items()
            )
            assert self.scale * paid <= (self.scale + (1 if no_fees else 2)) * fresh
        return paid, min(opt.values())


def balances(policy):
    options = [range(1 - b, b + 1) for b in policy.thresholds]
    return [s for s in product(*options) if policy.fits(frozenset(i for i, v in enumerate(s) if v))]


def prove(policy, schedules, updates):
    oracle = Oracle(policy)
    states = balances(policy)
    potential = {s: {a: oracle.phi(s, a) for a in oracle.caches} for s in states}
    stats = Counter(states=len(states), caches=len(oracle.caches), width_plus_one=oracle.d)

    def check(old, new, price, moves, event):
        before, after = potential[old], potential[new]
        for (a, b), cost in moves.items():
            lhs = policy.scale * price + after[b] - before[a]
            assert lhs <= policy.scale * oracle.beta * cost, (
                old,
                new,
                price,
                a,
                b,
                event,
                lhs,
                cost,
            )
        stats["transitions"] += len(moves)

    def baseline(old, new, cost, rent, paid_update):
        for k in [2] if paid_update else [1, 2]:

            def budget(s):
                return sum(k * abs(v) if v < 0 else (k - 1) * v for v in s)

            assert policy.scale * cost + budget(new) - budget(old) <= (policy.scale + k) * rent

    for fees, stale in updates:
        moves = oracle.retention(fees, stale)
        for s in states:
            t, cost = policy.maintain(s, fees, stale)
            assert cost == sum(fees[i] for i, v in enumerate(t) if v > 0)
            assert all(t[i] == 0 for i in stale)
            check(s, t, cost, moves, (fees, stale))
            baseline(s, t, cost, 0, any(fees))
            stats["updates"] += 1
    for rates in schedules:
        for ids in oracle.universe:
            moves = oracle.service(ids, rates)
            for s in states:
                visit = policy.serve(s, ids, *rates)
                assert visit.hits == {i for i in ids if s[i] > 0}
                pending = ids - visit.hits
                assert visit.built <= pending
                lhs, rhs, direct = rates
                cap = tuple(
                    min(direct[i], policy.thresholds[i] - abs(s[i])) for i in range(policy.n)
                )
                check_plan(visit.funding, policy.edges, pending, lhs, rhs, cap)
                check_plan(visit.rental, policy.edges, pending - visit.built, *rates)
                assert visit.cost == visit.rental.cost + sum(policy.b[i] for i in visit.built)
                check(s, visit.state, visit.cost, moves, (ids, rates))
                baseline(s, visit.state, visit.cost, moves[frozenset(), frozenset()], False)
                stats["services"] += 1
                stats["drains"] += visit.drains
                stats["served_and_evicted"] += sum(visit.state[i] <= 0 for i in visit.built)
                stats["shared_savings"] += int(
                    visit.rental.cost
                    < sum(
                        min(lhs[policy.edges[i][0]], rhs[policy.edges[i][1]], direct[i])
                        for i in pending - visit.built
                    )
                )
    return dict(stats)


def exercise():
    pairs = [(0, 0), (0, 1), (1, 0), (1, 1)]
    examples = {
        "slots": (pairs, (2, 2, 2, 2), lambda s: len(s) <= 2),
        "weighted": (pairs, (1, 2, 3, 2), lambda s: sum((1, 1, 2, 3)[i] for i in s) <= 3),
        "conflicts": (pairs, (2, 2, 1, 2), lambda s: not ({0, 1} <= s or {1, 2, 3} <= s)),
        "parallel": (pairs[:3] + [pairs[1]], (1, 3, 2, 1), lambda s: len(s) <= 1),
    }
    report = {}
    for label, (edges, builds, fits) in examples.items():
        setting = online.Policy(edges, builds, fits)
        rates = [
            ({0: u, 1: v}, {0: t, 1: w}, d)
            for u, v, t, w in [
                (0, 1, 1, 0),
                (1, 1, 1, 1),
                (1, 4, 3, 1),
                (3, 2, 1, 5),
                (5, 0, 3, 2),
                (8, 8, 8, 8),
            ]
            for d in [builds, (0, 1, 0, 1), (1, 1, 1, 1)]
        ]
        fees = list(product(range(3), repeat=4))
        payments = [(fee, frozenset()) for fee in fees] + [
            ((1, 2, 0, 1), s) for s in subsets(range(4)) if s
        ]
        assert len(set(payments)) == len(payments) == 96
        report[label] = prove(setting, rates, payments)
    for scale in (2, 3, 8):
        edges = pairs[:3]
        builds = (1, 1, 2)
        p = online.Policy(edges, builds, lambda s: len(s) <= 2, scale=scale)
        rates = [
            ({0: u, 1: v}, {0: t, 1: w}, d)
            for u, v, t, w in [(0, 1, 1, 0), (1, 1, 1, 1), (1, 4, 3, 1), (5, 5, 5, 5)]
            for d in [builds, (0, 1, 0)]
        ]
        payments = [(fee, frozenset()) for fee in product(range(3), repeat=3)]
        report[f"scale{scale}"] = prove(p, rates, payments)
    assert sum(v["served_and_evicted"] for v in report.values()) > 0
    assert sum(v["shared_savings"] for v in report.values()) > 0
    return report


if __name__ == "__main__":
    print(json.dumps(exercise(), indent=2, sort_keys=True))
