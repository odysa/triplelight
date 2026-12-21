"""Offline union-of-postings objective with fixed or enumerated continuation prefixes."""
from dataclasses import dataclass
from itertools import product
from math import prod

from ..oracle.cut import Certificate, _Flow


@dataclass(frozen=True)
class PhysicalPrice:
    ordinary: int  # excludes every key paid by a shared prefix
    shared: int
    levels: tuple

    @property
    def total(self):
        return self.ordinary + self.shared


def _ordinary(problem, s, t):
    f, r = problem.arms[0, s], problem.arms[1, t]
    a = f.arrival.get(t, len(f.events))
    b = min(r.arrival.get(v, len(r.events)) for v in (s, *problem.known[s]))
    intersections = ()
    if problem.meeting:
        intersections = ((x, r.arrival[v]) for v, x in f.arrival.items() if v in r.arrival)
    return Certificate.witnesses(a, b, intersections)


def _solve(problem, certs, prepaid):
    # Source-side = selected forward, unselected reverse. Each physical
    # token has one auxiliary node, irrespective of the number of roots.
    flow = _Flow()
    source, sink = flow.node(), flow.node()
    infinite = 1 + problem.value(problem.keys)
    postings, ordinary = {}, {}
    for (s, t), certificate in certs.items():
        for a, b in certificate.clauses():
            for arm, depth in (((0, s), a), ((1, t), b)):
                nodes = ordinary.setdefault(arm, [])
                events = problem.arms[arm].events
                while len(nodes) < depth:
                    index = len(nodes)
                    event = flow.node()
                    key = events[index][0]
                    if key not in postings:
                        price = 0 if key in prepaid else problem.price(key)
                        postings[key] = flow.node()
                        if arm[0]:
                            flow.arc(source, postings[key], price)
                        else:
                            flow.arc(postings[key], sink, price)
                    token = postings[key]
                    if arm[0]:
                        flow.arc(token, event, infinite)
                        if index:
                            flow.arc(nodes[-1], event, infinite)
                    else:
                        flow.arc(event, token, infinite)
                        if index:
                            flow.arc(event, nodes[-1], infinite)
                    nodes.append(event)
            flow.arc(ordinary[1, t][b - 1], ordinary[0, s][a - 1], infinite)
    cost, side = flow.cut(source, sink)
    held = set(prepaid)
    for arm, nodes in ordinary.items():
        enabled = [bool(side[v]) != bool(arm[0]) for v in nodes]
        length = sum(enabled)
        if not all(enabled[:length]):
            raise ArithmeticError("offline prefix has a gap")
        held.update(key for key, _ in problem.arms[arm].events[:length])
    amount = problem.value(held - prepaid)
    if cost != amount:
        raise ArithmeticError("cut cost differs from physical union")
    return cost, held


def frontier(problem, *, max_products=100_000):
    """All useful shared lengths. Return the zero-shared plan first."""
    certs = {p: _ordinary(problem, *p) for p in dict.fromkeys(problem.demands)
             if p not in problem.free}
    arrivals = {}
    for s, t in certs:
        for a in problem.known[s]:
            k = problem.arms[2, a].arrival.get(t)
            if k:
                arrivals.setdefault(a, set()).add(k)
    choices = [[0, *sorted(lengths)] for lengths in arrivals.values()]
    if prod(map(len, choices)) > max_products:
        raise ValueError("continuation product budget exceeded")
    for levels in product(*choices):
        selected = dict(zip(arrivals, levels))
        prepaid = {key for a, length in selected.items()
                   for key, _ in problem.arms[2, a].events[:length]}
        remaining = {(s, t): c for (s, t), c in certs.items()
                     if not any(problem.arms[2, a].reaches(t, selected.get(a, 0))
                                for a in problem.known[s])}
        price, held = _solve(problem, remaining, prepaid)
        positions = problem.depths(held)
        for arm in problem.arms:
            if arm[0] == 2:
                positions[arm] = selected.get(arm[1], 0)
        if any(problem.answer(*p, positions) is None for p in certs):
            raise ArithmeticError("min-cut witness missed a demand")
        yield PhysicalPrice(price, problem.value(prepaid), tuple(sorted(selected.items())))


def powerset(problem, *, max_keys=16):
    """Brute force arbitrary physical purchase sets without a flow or a breakpoint."""
    if len(problem.keys) > max_keys:
        raise ValueError("physical subset budget exceeded")
    ordinary = augmented = None
    keys = list(problem.keys)
    for n in range(1 << len(keys)):
        held = {key for i, key in enumerate(keys) if n >> i & 1}
        total = problem.value(held)
        if ordinary is not None and total >= ordinary:
            continue
        if problem.solved(held, shared=False):
            ordinary = total
            augmented = total if augmented is None else min(augmented, total)
        elif (augmented is None or total < augmented) and problem.solved(held, shared=True):
            augmented = total
    if ordinary is None or augmented is None:
        raise ArithmeticError("finite complete tapes did not settle the demands")
    return ordinary, augmented
