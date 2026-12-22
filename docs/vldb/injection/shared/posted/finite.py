"""Binary answers and sufficient purchases by direct disclosure enumeration."""
from collections import Counter, defaultdict
from fractions import Fraction
from functools import reduce
from hashlib import sha256
from itertools import combinations, product
import json
from operator import and_
from random import Random

from . import cover, score
from ..finite import subsets
from ...factor_span import require
from ....cardinality.capture import canonical


def direct(rows):
    """Disclose all labels internal to each vertex set. Compare every other binary answer."""
    vertices = sorted(set().union(*rows.values()))
    answers = sorted({tuple(int(all(v in active for v in row)) for row in rows.values())
                      for active in subsets(vertices)})
    candidates = defaultdict(list)
    for subset in subsets(vertices):
        active = frozenset(subset)
        fields = [i for i, row in rows.items() if active.issuperset(row)]
        feasible = defaultdict(list)
        for data in answers:
            feasible[tuple(data[i] for i in fields)].append(data)
        for group in feasible.values():
            if len(group) == 1:
                candidates[group[0]].append(active)
    for answer in answers:
        paid = reduce(and_, candidates[answer])
        require(paid in candidates[answer], "no least feasible set")
        yield dict(enumerate(answer)), paid


def grid(catalogs):
    digest = sha256()
    stats = Counter()
    worst = defaultdict(Fraction)
    for edges in catalogs:
        rows = dict(enumerate(edges))
        vertices = sorted(set().union(*edges))
        data = tuple(direct(rows))
        stats.update(catalogs=1, independent_answers=len(data))
        for weight in (0, 1, -1):
            prices = {x: 1 if not weight else 3 ** (i if weight > 0 else len(vertices) - 1 - i)
                      for i, x in enumerate(vertices)}
            graph = cover.Cover(rows, prices)
            stats.update(repair_graphs=bool(graph.repairs),
                         overlap_graphs=sum(map(len, graph.groups.values())) > len(graph.outside))
            digest.update(canonical([edges, prices]))
            for answers, required in data:
                require(score.optimal(graph, answers) == required, "certificate formula")
                costs = Counter()
                outcomes, counts, _ = score.outcomes(graph, answers, required, digest=False)
                for paid, mass in outcomes.items():
                    for name, probability in mass.items():
                        costs[name] += graph.cost(paid) * probability
                for name, amount in costs.items():
                    worst[name] = max(worst[name], amount / graph.cost(required))
                digest.update(canonical([sorted(required), [score.ratio(v) for v in costs.values()]]))
                stats.update(counts)
                stats.update(runs=1, omitted=bool(graph.outside - required), distinct=len(set(costs.values())) > 1)
    return dict(stats=stats, largest_ratio={name: score.ratio(v) for name, v in worst.items()},
                trace=digest.hexdigest())


def lower(h, leaves, spread):
    require(h > 0 and h % 2 == 0, "take an even matched clique")
    total = h * (leaves + 1)
    prices = {x: 1 if x < h else spread for x in range(total)}
    rows = dict(enumerate(combinations(range(h), 2)))
    # Keys from the clique are distinct from leaf indices in the label space.
    last = len(rows)
    rows.update({last+i: (i // leaves, h+i) for i in range(h * leaves)})
    graph = cover.Cover(rows, prices)
    require(graph.centers == frozenset(range(h)), "expected internal clique matching")
    expected = graph.cost(graph.centers) + leaves * spread
    charges = Counter()
    states = Counter()
    max_cost = 0
    for label in range(last, last + h * leaves):
        answers = {k: int(k == label) for k in rows}
        required = score.optimal(graph, answers)
        require(graph.cost(required) == expected, "clique optimum")
        results, counts, _ = score.outcomes(graph, answers, required, digest=False)
        states.update(counts)
        amounts = Counter()
        for paid, probabilities in results.items():
            for name, mass in probabilities.items():
                amounts[name] += graph.cost(paid) * mass
        max_cost = max(max_cost, amounts["minimum"])
        charges.update(amounts)
    require(max_cost == graph.cost(prices) and
            set(charges.values()) == {h * leaves * (expected + Fraction((h-1) * leaves * spread, 2))},
            "clique rank formula")
    return dict(centers=h, leaves=leaves, spread=spread, counters=states, optimum=expected,
                deterministic_max=score.ratio(max_cost),
                mean_each=score.ratio(charges["minimum"] / (h * leaves)))


def panel():
    four = list(combinations(range(4), 2)) + [(i,) for i in range(4)]
    five = list(combinations(range(5), 2))
    six = list(combinations(range(6), 2)) + [(i,) for i in range(6)]
    rng = Random(574303)
    extra = [rng.choices(six, k=rng.randint(4, 16)) for _ in range(200)]
    return dict(format="posted-factors-v1", four=grid(list(subsets(four))[1:]),
                five=grid(list(subsets(five))[1:]), six=grid(extra),
                clique=[lower(h, leaves, spread) for h, leaves, spread in
                        product((2, 4, 6, 8), (1, 3), (1, 17))])


if __name__ == "__main__":
    print(json.dumps(panel(), sort_keys=True, indent=2))
