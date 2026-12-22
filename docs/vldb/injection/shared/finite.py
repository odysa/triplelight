"""Finite binary oracle by direct transcript comparison, with independent policy enumeration."""
from collections import Counter, defaultdict
from functools import cache
from hashlib import sha256
from itertools import combinations, product
import json
from random import Random

from . import core, twins
from .. import product_blockers
from ..factor_span import require
from ...cardinality.capture import canonical


def subsets(items):
    for n in range(len(items)+1):
        yield from combinations(items, n)


def transcript(truth, ask):
    return tuple(truth[k] for k in ask)


def grid(rows, n, stats, summary):
    universe = frozenset().union(*rows.values())
    shapes = set(map(frozenset, rows.values()))
    vectors = {tuple(int(all(values[v] for v in row)) for row in rows.values())
               for values in product((0, 1), repeat=n)}
    evidence = defaultdict(list)
    distinct = {}
    exposures = {}
    for ask in subsets(rows):
        classes = defaultdict(list)
        for truth in sorted(vectors):
            classes[transcript(truth, ask)].append(truth)
        covered = frozenset().union(*(rows[k] for k in ask))
        exposures[ask] = covered
        distinct[ask] = classes
        for answers in classes.values():
            if len(answers) == 1:
                evidence[answers[0]].append(covered)
    minimum = {t: frozenset.intersection(*evidence[t]) for t in vectors}
    for truth, charged in minimum.items():
        positive = frozenset().union(*(rows[k] for k in rows if truth[k]))
        require(charged in evidence[truth] and charged == core.needed(shapes, positive), "wrong optimum set")
        result = core.close(rows, {}, truth.__getitem__)
        require(result.exposed <= charged and all(truth[i] == 0 for i in result.skipped),
                "unnecessary charge or wrong zero")
        if not result.open:
            require(result.exposed == charged, "missed an unavoidable resource")
        stats.update(vectors=1, settled=not result.open, states=result.states)

    official = {}
    for ask, classes in distinct.items():
        for answers, feasible in classes.items():
            guaranteed = frozenset.intersection(*(minimum[t] for t in feasible))
            permitted = exposures[ask] | guaranteed
            facts = core.Shapes(rows, dict(zip(ask, answers, strict=True)))
            witnesses = facts.avoidable()
            require(set(witnesses) == universe - permitted, "protected set differs from direct oracle")
            for v, active in witnesses.items():
                probe = tuple(twins.values(rows, active).values())
                require(probe in feasible and v not in minimum[probe], "bad avoiding assignment")
            official[ask, answers] = permitted
            stats.update(transcripts=1, checked=len(universe - exposures[ask]), avoidable=len(witnesses))
            summary.update(canonical([rows, ask, answers, sorted(permitted)]))

    @cache
    def solvable(ask, answers):
        feasible = distinct[ask][answers]
        if len(feasible) == 1:
            return True
        for i in rows:
            if i in ask or not official[ask, answers].issuperset(rows[i]):
                continue
            if len({t[i] for t in feasible}) < 2:
                continue
            next_ask = tuple(sorted((*ask, i)))
            next_values = sorted({transcript(t, next_ask) for t in feasible})
            if all(solvable(next_ask, key) for key in next_values):
                return True
        return False

    finite = solvable((), ())
    succeeds = all(not core.close(rows, {}, v.__getitem__).open for v in sorted(vectors))
    require(succeeds == finite, "wrong hidden-price classification")
    stats.update(catalogs=1, universal=finite, certificate_masks=sum(map(len, evidence.values())),
                 decisions=solvable.cache_info().misses)
    solvable.cache_clear()

def catalog(n, terms, *, random_samples=0):
    digest = sha256()
    stats = Counter()
    if random_samples:
        rng = Random(2009)
        cases = [rng.choices(terms, k=rng.randint(1, 6)) for _ in range(random_samples)]
    else:
        cases = list(subsets(terms))[1:]
    for data in cases:
        grid(dict(enumerate(data)), n, stats, digest)
    return dict(stats=stats, digest=digest.hexdigest())


def reduction(clauses):
    truth = product_blockers.satisfy(clauses) is not None
    graph = twins.construct(clauses)
    rows = graph.pairs
    earlier = twins.zero_history(rows)
    shape = core.Shapes(rows, earlier)
    skipped = shape.avoidable()
    require((0 in skipped) == truth and 1 in skipped, "formula correspondence")
    for x, witness in skipped.items():
        values = twins.values(rows, witness)
        require(not any(values[k] for k in earlier), "lost zero constraint")
        active = frozenset().union(*(rows[i] for i in values if values[i]))
        require(x not in core.needed(shape.all, active), "wrong avoidance")
        if x == 0:
            signs = {label for label, pair in graph.literals.items() if not active.isdisjoint(pair)}
            require(not signs.intersection(-x for x in signs) and
                    all(signs.intersection(c) for c in graph.incidence), "invalid decoded assignment")
    empty = core.close(rows, {}, lambda _: 0)
    require(bool(empty.open) == truth, "empty closure")
    for e in sorted(earlier):
        data = twins.values(rows, set(rows[e]))
        require(not core.close(rows, {}, data.__getitem__).open, "positive center-free edge failed")
    return dict(sat=truth, products=len(rows), free_centers=len(earlier), search_states=shape.stats["states"])

def panel():
    formulas = [[(1, 1, 1)], [(1, 1, 1), (-1, -1, -1)], [(1, 2, 1), (-1, -2, -1)],
                [(1, 1, 1), (-1, 2, 2), (-2, 3, 3), (-3, -3, -3)],
                [(i, j, i) for i in (1, -1) for j in (2, -2)]]
    choices = list(product([1, 2, -1, -2], repeat=3))
    rng = Random(126)
    formulas += [rng.choices(choices, k=rng.randint(1, 4)) for _ in range(12)]
    return dict(format="shared-factors-v1",
                pairs_four=catalog(4, list(combinations(range(4), 2))),
                general_three=catalog(3, list(subsets(range(3)))[1:]),
                sample_five=catalog(5, list(subsets(range(5)))[1:], random_samples=144),
                reductions=[reduction(case) for case in formulas])


if __name__ == "__main__":
    print(json.dumps(panel(), sort_keys=True, indent=2))
