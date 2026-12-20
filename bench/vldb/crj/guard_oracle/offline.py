"""Exact offline coverage in a restricted proof system, independent of online scheduling."""
from collections import Counter, defaultdict
from math import inf

from .comparator import key, require, response


def shortest(lists):
    """Best possible sequence of monotone seeks on a single projected variable."""
    lower = steps = 0
    while True:
        best = max((min((v for v in support if v >= lower), default=inf) for support in lists),
                   default=lower)
        steps += 1
        if best == inf:
            return steps
        if best == lower:
            return inf
        lower = best


def distance(atoms, frame):
    """A zero count ends the proof. Otherwise some variable must exhaust a support."""
    _, _, seed, graph = frame
    by_variable = defaultdict(list)
    for pattern in atoms:
        hits = list(response(graph, pattern, seed))
        if not hits:
            return 1
        for col in (0, 2):
            x = pattern[col]
            if isinstance(x, str) and x not in seed:
                by_variable[x].append({t[col] for t in hits})
    return min((shortest(groups) for groups in by_variable.values() if len(groups) > 1), default=inf)


def optimum(truth, budget):
    """0/1 knapsack on exact scope-and-binding classes. The benefit is frame multiplicity."""
    weights = Counter()
    costs = {}
    for frame, bag in zip(truth.frames, truth.rows, strict=True):
        identity = key(truth.case, frame)
        steps = distance(truth.case.atoms, frame)
        require(steps == costs.setdefault(identity, steps), "unsafe cache equivalence")
        require(steps == inf or not bag, "spurious oracle certificate")
        weights[identity] += 1
    best = [0] * (budget + 1)
    for identity, steps in costs.items():
        if steps <= budget:
            for b in range(budget, steps - 1, -1):
                best[b] = max(best[b], best[b-steps] + weights[identity])
    return best, sum(weights[k] for k, length in costs.items() if length != inf)
