"""Exact layout selection for unrestricted donor batches and bounded adjacent continuations."""

from collections import Counter, defaultdict
from functools import partial
from pathlib import Path
import sys

from demand_chains import Chain
from demand_model import require
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "crj"))
from oracle.cut import minimum_cut


def unrestricted(case):
    """One auxiliary node per demand-distinct donor. Contract every intervening unrequested gap."""
    choices = {i: n for n, i in enumerate(sorted(case.offers), 2)}
    next_vertex = 2 + len(choices)
    total = sum(case.reward.values())
    arcs = [(0, choices[i], payoff) for i, payoff in case.reward.items()]
    for ranks, weight in case.queries:
        eligible = [i for i in ranks if i in choices]
        need = sorted({d for i in eligible for d in case.offers[i]})
        nodes = {}
        previous = None
        for d in need:
            current = nodes[d] = next_vertex
            next_vertex += 1
            gap = case.limits.call
            if previous is not None:
                gap = min(gap, case.offsets[d] - case.offsets[previous + 1])
                if gap < case.limits.call:
                    arcs.append((current, nodes[previous], weight * (case.limits.call - gap)))
            arcs.append((current, 1, weight * (case.lengths[d] + gap)))
            previous = d
        for i in eligible:
            arcs.extend((choices[i], nodes[d], total + 1) for d in case.offers[i])
    value, side = minimum_cut(next_vertex, arcs)
    subset = frozenset(i for i, v in choices.items() if v in side)
    result = case.evaluate(subset, case.uncapped_charge)
    require(total - value == result["gain"], "cut cost disagrees with direct scan")
    return subset, dict(nodes=next_vertex, arcs=len(arcs), cut=value)


def chain_requests(case):
    """Group demand subspans under the first rank of each continuation chain."""
    chains = list(case.sections(sorted(case.offers)))
    roots = {i: chain[0] for chain in chains for i in chain}
    spans = defaultdict(Counter)
    for ranks, weight in case.queries:
        for run in case.sections(i for i in ranks if i in roots):
            root = roots[run[0]]
            spans[root][run[0] - root, run[-1] + 1 - root] += weight
    return chains, spans


def bounded(case, reuse=False, *, verify=False):
    """A break in the legal continuation path separates the bounded donor objective exactly."""
    chains, spans = chain_requests(case)
    selected = set()
    optimum = 0
    for chain in chains:
        if len(chain) == 1:
            i = chain[0]
            if case.margin[i] > 0:
                selected.add(i)
                optimum += case.margin[i]
        else:
            run = Chain(case, chain)
            requests = spans[chain[0]]
            complete = (0, len(chain))
            if all(b - a == 1 or (a, b) == complete for a, b in requests):
                positions, value = run.common(requests[complete], reuse)
                if verify:
                    check, optimum_run = run.overlapping(requests, reuse)
                    require((len(positions), value) == (len(check), optimum_run), "chain optima disagree")
            else:
                positions, value = run.overlapping(requests, reuse)
            selected.update(positions)
            optimum += value
    solution = frozenset(selected)
    actual = case.evaluate(solution, partial(case.batch_charge, reuse=reuse))
    require(optimum == actual["gain"], "interval solution not executable")
    return solution
