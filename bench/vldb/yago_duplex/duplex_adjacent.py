"""Optimize two interleaved roles without permitting any descriptor-to-descriptor projection."""

from functools import partial

from duplex_inputs import require
from duplex_paths import legal, paths
from demand_chains import Chain
from demand_solver import chain_requests


def options(case, rows, requests, reuse, general):
    """Emit each last batch for common demand, or each complete selected run for partial overlaps."""
    if len(rows) == 1:
        yield [(1, False, case.margin[rows[0]])]
        return
    segment = Chain(case, rows)
    full = 0, len(rows)
    if not general and all(b - a == 1 or (a, b) == full for a, b in requests):
        for b in range(1, len(rows) + 1):
            yield [(b - a, carry, gain) for a, carry, gain in segment.batches(b, requests[full], reuse)]
    else:
        for b, gains in enumerate(segment.weighted_columns(requests, reuse), 1):
            yield [(b - a, False, segment.margin[b] - segment.margin[a] + gains[a]) for a in range(b)]


def tables(pair, reuse, general):
    """Chains are visited in logical order, interleaved with the conflicting other role."""
    streams = {}
    for role, case in enumerate(pair):
        chains, spans = chain_requests(case)
        for chain in chains:
            source = options(case, chain, spans[chain[0]], reuse, general)
            for i in chain:
                streams[role, i] = source
    return streams


def plan(component, pair, streams):
    best, ending, trace = [(0, 0)], [], []
    for p, vertex in enumerate(component):
        score = choice = None
        role, rank = vertex
        if rank in pair[role].offers:
            alternatives = next(streams[vertex]) if streams else [(1, False, pair[role].margin[rank])]
            for count, carry, gain in alternatives:
                start = p - 2 * (count - 1)
                require(start >= 0 and component[start] == (role, rank - count + 1),
                        "run crosses a different component")
                if carry:
                    require(start >= 2 and ending[start - 2] is not None, "missing carry predecessor")
                    value, stored = ending[start - 2]
                else:
                    value, stored = best[max(0, start - 1)]
                candidate = value + gain, stored - count
                if score is None or candidate > score:
                    score, choice = candidate, (start, carry)
        ending.append(score)
        trace.append(choice)
        best.append(max(score, best[-1]) if score is not None else best[-1])
    selected = []
    p, forced = len(component) - 1, False
    while p >= 0:
        if forced or best[p + 1] > best[p]:
            start, forced = trace[p]
            selected.extend(component[start:p + 1:2])
            p = start - 2
        else:
            p -= 1
    return selected, best[-1][0]


def price(pair, chosen, reuse):
    require(legal(pair, chosen), "mixed layout has a reference chain")
    if reuse is None:
        return sum(case.margin[i] for case, selected in zip(pair, chosen, strict=True) for i in selected)
    return sum(case.evaluate(selected, partial(case.batch_charge, reuse=reuse))["gain"]
               for case, selected in zip(pair, chosen, strict=True))


def solve(pair, reuse=True, *, general=False):
    """Pass None to disable all same-role cooperation while retaining exclusion constraints."""
    streams = None if reuse is None else tables(pair, reuse, general)
    picked = set(), set()
    total = 0
    for component in paths(pair):
        selected, value = plan(component, pair, streams)
        total += value
        for role, i in selected:
            picked[role].add(i)
    chosen = tuple(map(frozenset, picked))
    require(total == price(pair, chosen, reuse), "two-role path price mismatch")
    return chosen, total
