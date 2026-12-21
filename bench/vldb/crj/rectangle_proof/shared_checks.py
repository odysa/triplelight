"""Union prices, explicit cached-work obstruction and rational-rate finite checks."""
from collections import Counter
from fractions import Fraction
from itertools import product
import argparse
import json
from random import Random

from .shared_cut import frontier, powerset
from .shared_keys import Instance, schedule
from .walks import Snapshot


RATES = tuple(map(Fraction, ("0", "1/7", "2/5", "1/2", "3/4", "1")))


def _judge(graph, pairs, anchors, plus, inverse, meeting, *, priced=False, brute=False, ledger=None):
    closure = graph.closure({s for s, _ in pairs}, plus, inverse)
    expected = [t in closure[s] for s, t in pairs]
    problem = Instance(graph, pairs, anchors, plus=plus, inverse=inverse, meeting=meeting)
    if priced:
        prices = {(side, row, prev): 1 + (side + row + (prev or 0)) % 3
                  for side, row, prev in problem.keys}
        problem = Instance(graph, pairs, anchors, plus=plus, inverse=inverse,
                           meeting=meeting, price=prices)
    plans = list(frontier(problem))
    ordinary, augmented = plans[0].total, min(plan.total for plan in plans)
    if brute and powerset(problem) != (ordinary, augmented):
        raise ArithmeticError("incorrect key-price oracle")
    counts = Counter(cases=1, prices=len(plans), brute=int(brute), ordinary=ordinary,
                     augmented=augmented, strict_improvement=int(augmented < ordinary),
                     priced=int(priced), multi=int(problem.width > 1))
    clocks, quota = {}, []
    for rate in RATES:
        scale = 2 + problem.width * rate
        bound = min(scale * (p.ordinary + p.shared / rate) for p in plans) if rate else 2 * ordinary
        methods = ["clocks"]
        if not priced and problem.width == 1 and all(problem.known.values()) and len(
                {arm for arm in problem.arms if arm[0] == 2}) == 1:
            methods.append("quota")
        for policy in methods:
            stats, verdicts = schedule(problem, rate, policy=policy)
            if verdicts != expected or stats.cost > bound:
                raise ArithmeticError((policy, rate, stats, bound, verdicts, expected))
            if rate and stats.cost > scale * augmented / rate:
                raise ArithmeticError("augmented ratio")
            if stats.cost > scale * ordinary:
                raise ArithmeticError("ordinary ratio")
            counts.update({policy: 1, policy + "_work": stats.cost,
                           policy + "_replays": stats.replays, "conflicts": stats.conflicts})
            if policy == "clocks":
                clocks[rate] = stats.cost
                counts["tight_envelope"] += int(stats.cost > 0 and stats.cost == bound)
            else:
                quota.append(stats.cost)
                counts["quota_less"] += int(stats.cost < clocks[rate])
                counts["quota_more"] += int(stats.cost > clocks[rate])
    for rate in RATES[1:]:
        counts["more_than_ordinary"] += int(clocks[rate] > clocks[0])
        counts["less_than_ordinary"] += int(clocks[rate] < clocks[0])
    if ledger is not None:
        ledger.append([ordinary, augmented, list(clocks.values()), quota])
    return counts


def _graphs(n):
    arcs = list(product(range(n), repeat=2))
    for mask in range(1 << len(arcs)):
        edges = [edge for i, edge in enumerate(arcs) if mask & (1 << i)]
        yield Snapshot(range(n), edges), edges


def _known(edges, inverse):
    known = {}
    for u, v in edges:
        s, t = (v, u) if inverse else (u, v)
        known.setdefault(s, []).append(t)
    return known


def exhaustive(n, ledger=None):
    counts = Counter()
    for i, (graph, edges) in enumerate(_graphs(n)):
        pairs = list(product(range(n), repeat=2))
        pairs.extend((pairs[-1], pairs[i % len(pairs)]))
        for plus, inverse, meeting in product((False, True), repeat=3):
            known = _known(edges, inverse)
            for priced in ([False, True] if n == 2 else [bool(i % 2)]):
                trial = _judge(graph, pairs, known, plus, inverse, meeting,
                               priced=priced, brute=n == 2, ledger=ledger)
                counts.update(trial)
    return counts


def random_trials(limit, seed, ledger=None):
    rng = Random(seed)
    counts = Counter()
    for trial in range(limit):
        n = rng.randrange(3, 8)
        nodes = list(range(n))
        inverse = bool(rng.getrandbits(1))
        edges = [(u, v) for u, v in product(nodes, repeat=2) if rng.random() < 0.24]
        if trial % 2 == 0:
            sources = nodes[:rng.randrange(1, n + 1)]
            a = rng.choice(nodes)
            known = {s: [a] for s in sources}
            edges.extend((a, s) if inverse else (s, a) for s in sources)
        else:
            sources = nodes
            known = {s: v[:2] for s, v in _known(edges, inverse).items() if rng.getrandbits(1)}
        pairs = [(rng.choice(sources), rng.choice(nodes)) for _ in range(1 + rng.randrange(12))]
        pairs.extend(pairs[:2])
        rng.shuffle(pairs)
        case = _judge(Snapshot(nodes, edges), pairs, known, bool(rng.getrandbits(1)),
                      inverse, bool(rng.getrandbits(1)), priced=trial % 4 == 3, ledger=ledger)
        counts.update(case)
    return counts


def common_tail(n, length):
    """All negative. Shared anchor is a dead end, but another path is reused."""
    sources = list(range(n))
    a = n
    b = n + 1
    t = b + length + 1
    depth = 2 * length + 5
    d = t + n * depth + 1
    arcs = [(s, v) for s in sources for v in (a, b)]
    arcs.extend((i, i + 1) for i in range(b, b + length))
    arcs.extend((i + 1, i) for i in range(t, d - 1))
    arcs.append((t, d))
    return Snapshot(range(d + 1), arcs), [(s, t) for s in sources], {s: [a] for s in sources}


def obstruction(n, length):
    g, pairs, known = common_tail(n, length)
    problem = Instance(g, pairs, known)
    optimum = 3 * n + 2 * length + 2
    prices = list(frontier(problem))
    if len(prices) != 1 or prices[0].total != optimum:
        raise ArithmeticError("unexpected common-tail optimum")
    strategies = {}
    for name in ("logical", "quota", "clocks"):
        result, labels = schedule(problem, Fraction(1), policy=name)
        # Early A exhaustion already paid one of the forward union keys.
        expected = n * (2 * length + 5) if name == "logical" else optimum - 1
        if any(labels) or result.purchases != optimum + expected:
            raise ArithmeticError((name, expected, result))
        strategies[name] = result.summary()
    return dict(n=n, length=length, optimum=optimum, methods=strategies)


def _ratios(trials):
    """Nearest-rank quantiles of charged work relative to the augmented union price."""
    rows = [row for family in trials.values() for row in family]
    summary = []
    for index, rate in enumerate(RATES):
        ratios = sorted(Fraction(prices[index], optimum)
                        for _, optimum, prices, _ in rows if optimum)
        quantiles = {str(p): str(ratios[(len(ratios) * p - 1) // 100])
                     for p in (50, 95, 99, 100)}
        summary.append(dict(rate=str(rate), nonzero=len(ratios), quantiles=quantiles,
                            less=sum(cost[index] < cost[0] for _, _, cost, _ in rows),
                            more=sum(cost[index] > cost[0] for _, _, cost, _ in rows)))
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("part", choices=("finite", "ledger", "obstruction"))
    part = parser.parse_args().part
    if part != "obstruction":
        trials = dict(two=[], three=[], shuffled=[])
        result = dict(two=exhaustive(2, trials["two"]), three=exhaustive(3, trials["three"]),
                      seed=18907, shuffled=random_trials(3000, 18907, trials["shuffled"]),
                      rates=list(map(str, RATES)))
        if part == "ledger":
            for family, rows in trials.items():
                for i, row in enumerate(rows):
                    print(json.dumps([family, i, *row], separators=(",", ":")))
            raise SystemExit(0)
        result["versus_augmented"] = _ratios(trials)
    else:
        result = [obstruction(n, n) for n in (2, 4, 8, 16, 32, 64)]
    print(json.dumps(result, sort_keys=True, indent=2))
