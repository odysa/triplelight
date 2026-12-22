"""Exact branch verification for posted prices. Oracle information never enters policy.py."""
from collections import Counter
from fractions import Fraction
from hashlib import sha256

from . import policy
from .. import core
from ...factor_span import require
from ....cardinality.capture import canonical


def optimal(graph, answers):
    positive = core.factors(graph.rows[k] for k, v in answers.items() if v)
    return core.needed(set(graph.rows.values()), positive)


def sponsor_check(graph, needed):
    optional = graph.outside - needed
    used = {graph.sponsors[b] for b, group in graph.groups.items() if group & optional}
    require(used <= needed & graph.centers, "nonmandatory sponsor")
    excess = graph.centers - needed
    require(graph.cost(excess - graph.repairs) <= graph.cost(needed), "dual charge")
    if graph.repairs:
        harmonic = sum(Fraction(1, i+1) for i in range(len(graph.prices)))
        require(graph.spread > 1 and graph.cost(graph.repairs) <= harmonic * graph.cost(needed),
                "repair charge")
    require(needed <= graph.prices.keys(), "unknown factor")


def witness_check(graph, needed, state, choices, after):
    require(state.claimed <= needed, "unnecessary claim")
    residual = graph.cost((graph.outside & needed) - state.claimed)
    targets = (state.unresolved - needed)
    for x in targets:
        for y in graph.neighbors[x] - state.dead:
            require(any(y in child.dead and graph.groups[b] <= needed
                        and graph.cost(child.claimed - state.claimed) >= choices[b][1]
                        for b, child in after.items()), "missing witness")
    for b, child in after.items():
        require(state.exposed < child.exposed and state.claimed <= child.claimed
                and state.dead <= child.dead and child.unresolved < state.unresolved,
                "nonmonotone branch")
        if choices[b][0] - needed:
            cheapest = min(d for _, d in choices.values())
            require(cheapest <= residual, "deterministic risk")


def check_risk(graph, needed, results, powers):
    outside = graph.outside - needed
    residual = graph.cost(graph.outside & needed)
    touching = {b: graph.cost(group & outside) for b, group in graph.groups.items() if group & outside}
    wasted = sum(graph.cost(exposed & outside) * probabilities["minimum"]
                 for exposed, probabilities in results.items())
    require(wasted <= min(len(touching) * residual, graph.cost(outside)), "outside batch price")
    if not outside:
        return
    for name, q in powers.items():
        if q is None:
            continue
        for x in outside:
            risk = sum(probabilities[name] for exposed, probabilities in results.items() if x in exposed)
            if not residual:
                require(not risk, "charged avoidable outside without witness budget")
                continue
            rates = sum(policy.rate(w, q) for b, w in touching.items() if x in graph.groups[b])
            margin = 1 if q % 64 == 0 else Fraction(65537, 65536)**2
            require(4 * risk**2 * policy.rate(residual, q) <= margin * rates, "individual risk")


def ratio(x):
    return [x.numerator, x.denominator]


def outcomes(graph, answers, needed, *, exact_rows=None, limit=100_000, digest=True):
    """Accumulate exact reach probabilities over strictly increasing closed exposed sets."""
    sponsor_check(graph, needed)
    require(len(graph.outside) <= 512, "outside limit")
    powers = dict(minimum=None, inverse=64, square=128, tuned=policy.tuned(graph))
    trace = sha256()
    states, weights, terminal = {}, {}, {}
    agenda = [set() for _ in range(len(graph.outside) + 1)]
    stats = Counter()

    def register(exposed):
        if exposed in states:
            return states[exposed]
        state = policy.close(graph, exposed, answers.__getitem__)
        key = state.exposed
        if key not in states:
            require(len(states) < limit, "state limit")
            agenda[len(key) - len(graph.centers)].add(key)
            states[key] = state
            weights[key] = dict.fromkeys(powers, Fraction(0))
        return states[key]

    initial = register(graph.centers)
    weights[initial.exposed] = dict.fromkeys(powers, Fraction(1))
    for wave in agenda:
        for key in sorted(wave, key=sorted):
            state = states[key]
            if not state.unresolved:
                require(policy.predictions(graph, state) == answers, "changed answer")
                require(needed <= key, "underpaid certificate")
                if exact_rows is not None:
                    require(core.recover(exact_rows, state.answers) == answers, "independent reconstruction")
                terminal[key] = weights[key]
                continue
            choices = policy.transitions(graph, state)
            after = {b: register(key | added) for b, (added, _) in choices.items()}
            witness_check(graph, needed, state, choices, after)
            stats.update(actions=len(choices), nondeterministic=len(choices) > 1)
            for name, q in powers.items():
                distribution = policy.chances(choices, q)
                for b, probability in distribution.items():
                    weights[after[b].exposed][name] += weights[key][name] * probability
            if digest:
                trace.update(canonical([sorted(key), sorted(state.claimed),
                                        [(b, d, sorted(s)) for b, (s, d) in choices.items()]]))
    require(all(sum(v[k] for v in terminal.values()) == 1 for k in powers), "bad terminal probability")
    check_risk(graph, needed, terminal, powers)
    stats.update(states=len(states), leaves=len(terminal))
    if digest:
        trace.update(canonical([powers, [(sorted(v), [ratio(chance[k]) for k in powers])
                                        for v, chance in terminal.items()]]))
    return terminal, stats, trace.hexdigest()
