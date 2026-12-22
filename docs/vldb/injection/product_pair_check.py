"""Exact small-graph expectations for the width-two first-completion policy."""
import argparse
from collections import Counter
from fractions import Fraction
from functools import cache
from hashlib import sha256
from itertools import combinations, permutations, product
import json
from math import comb, factorial
from random import Random

from . import product_exhaust as examples, product_pair_order as pairs, product_probes as probes
from .factor_span import require
from ..cardinality.capture import canonical


def rates(catalog, values, *, by_label=False):
    """Eliminate initial unary decisions first. Count all variable orders on the remaining pairs."""
    player = pairs.initial(catalog)
    while len(keys := pairs.options(player)) == 1:
        key = keys[0]
        player.observe(key, values[key])
    edges = {k: player.support[k] for k in keys}
    if not edges:
        return {}
    return distribution(tuple(sorted(edges.items())), by_label)


@cache
def distribution(items, by_label):
    edges = dict(items)
    names = sorted(set().union(*edges.values()))
    rates = Counter(pairs.winner(edges, p, by_label=by_label) for p in permutations(names))
    total = factorial(len(names))
    require(sum(rates.values()) == total and rates.keys() == edges.keys(), "incomplete order count")
    return {k: Fraction(x, total) for k, x in rates.items()}


def expectation(catalog, values, weights):
    """Memoize response transcripts. There is no branching after all positives are known."""
    @cache
    def solve(keys):
        player = pairs.initial(catalog)
        for key in sorted(keys):
            player.observe(key, values[key])
        paid = 0
        while len(choices := pairs.options(player)) == 1:
            paid += 1
            key = choices[0]
            player.observe(key, values[key])
            keys = keys | {key}
        if not choices or not any(values[k] for k in choices):
            return Fraction(paid + len(choices))
        rate = sum(weights[k] for k in choices)
        return paid + 1 + sum(weights[k] * solve(keys | {k}) for k in choices) / rate

    result = solve(frozenset()), solve.cache_info().misses
    solve.cache_clear()
    return result


def verify(catalog, values, *, by_label=False):
    c = probes.cheapest(catalog, values, dict.fromkeys(catalog, 1)).size
    weights = rates(catalog, values, by_label=by_label)
    require(all(comb(c + 1, 2) * rate >= 1 for k, rate in weights.items() if values[k]),
            "positive edge below its rate floor")
    mean, transcripts = expectation(catalog, values, weights)
    ceiling = pairs.bound(len(catalog), c)
    require(c <= mean <= ceiling, "race price outside the analytic interval")
    return c, mean, ceiling, transcripts


def catalogs(vertices, unary, *, by_label=False):
    all_terms = list(combinations(range(vertices), 2))
    if unary:
        all_terms.extend((i,) for i in range(vertices))
    count, digest = Counter(), sha256()
    worst = Fraction(0)
    for mask in range(1, 1 << len(all_terms)):
        catalog = {i: row for i, row in enumerate(all_terms) if mask >> i & 1}
        count["catalogs"] += 1
        seen = {}
        for assignment in product([0, 1], repeat=vertices):
            truth = examples.example(catalog, assignment)
            signature = tuple(truth.values())
            if signature not in seen:
                seen[signature] = verify(catalog, truth, by_label=by_label)
                count["observables"] += 1
                count["transcripts"] += seen[signature][3]
            c, mean, cap, _ = seen[signature]
            worst = max(worst, mean / c)
            count["assignments"] += 1
            count["tight_mixed"] += c < len(catalog) and mean == cap and c > 1
            digest.update(canonical([mask, assignment, c, examples.fractions(mean)]))
    return dict(vertices=vertices, unary=unary, checks=count, worst=examples.fractions(worst),
                transcript_sha256=digest.hexdigest())


def star(count):
    # Active a,b. Zero u is the common center of every other edge.
    catalog = dict(enumerate([(0, 1), (1, 2)] + [(2, j) for j in range(3, count)]))
    values = {key: int(key == 0) for key in catalog}
    pair = Fraction(1, count * (count - 1))
    triple = pair / (count - 2)
    positive = Fraction(1, 3) + triple
    center = Fraction(1, 2 * count) + pair + triple
    leaves = count - 3
    other = (1 - positive - center) / leaves
    mean = 2 + leaves * other / (other + positive)
    fixed = Fraction(len(catalog) + 2, 2)
    if count <= 7:
        actual = rates(catalog, values)
        require(actual == {k: positive if k == 0 else center if k == 1 else other for k in catalog},
                "wrong star probabilities")
        require(verify(catalog, values)[1] == mean and examples.expectation(catalog, values) == fixed,
                "wrong star expectation")
    return dict(rows=len(catalog), uniform_classes=examples.fractions(fixed),
                first_completion=examples.fractions(mean))


def complete(n):
    catalog = dict(enumerate(combinations(range(n), 2)))
    values = {k: int(k == 0) for k in catalog}
    c = n - 1
    optimum = pairs.complete_mean(n, 2)
    if n <= 5:
        require(verify(catalog, values)[1] == optimum, "unattained expected completion")
    return dict(rows=len(catalog), certificate=c, attained=examples.fractions(optimum),
                general_ceiling=examples.fractions(pairs.bound(len(catalog), c)))


def mixed(size):
    """Non-squarefree duplicates and unsupported arithmetic orders are absent from the graph check."""
    rng = Random(88527)
    counter = Counter()
    digest = sha256()
    for _ in range(size):
        catalog = {}
        for i in range(rng.randint(3, 12)):
            symbols = rng.sample(range(6), rng.randint(1, 2))
            catalog[i] = tuple(sorted(v for v in symbols for _ in range(rng.randint(1, 3))))
        values = examples.example(catalog, [rng.randint(0, 3) for _ in range(6)])
        c, mean, _, _ = verify(catalog, values)
        paid, draws = pairs.run(catalog, values.__getitem__, rng)
        require(probes.recover(catalog, paid) == values, "sample did not reconstruct all products")
        counter.update(catalogs=1, inputs=len(catalog), probes=len(paid), draws=draws)
        digest.update(canonical([catalog, values, c, examples.fractions(mean), list(paid)]))
    return dict(checks=counter, transcript_sha256=digest.hexdigest())


def panel(small=False):
    observations = {}
    for tag, by_label in [("label_ties", True), ("endpoint_ties", False)]:
        graphs = [(4, False), (4, True)]
        if not small:
            graphs.append((5, False))
        observations[tag] = [catalogs(n, u, by_label=by_label) for n, u in graphs]
    return dict(format="wd-product-pair-order-v1", examples=observations,
                mixed=mixed(100 if small else 512),
                complete=[complete(n) for n in (3, 4, 5, 20, 100, 1000)],
                stars=[star(n) for n in (4, 5, 6, 7, 16, 128, 1024)])


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--small", action="store_true")
    print(json.dumps(panel(cli.parse_args().small), sort_keys=True, indent=2))
