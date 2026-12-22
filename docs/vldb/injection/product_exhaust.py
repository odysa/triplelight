"""Enumerate tiny monomial oracles, all candidate certificates and exact adaptive expectations."""
import argparse
from collections import Counter
from fractions import Fraction
from functools import lru_cache
from hashlib import sha256
from itertools import combinations, product
import json
from math import comb, prod

from . import product_probes as probes, product_space as space
from .factor_span import require
from ..cardinality.capture import canonical


def expectation(catalog, values):
    """Every adaptive branch reads only the chosen entry before recursing."""
    @lru_cache(maxsize=None)
    def solve(known):
        player = probes.State(catalog)
        for key in sorted(known):
            player.observe(key, values[key])
        options = player.choices()
        if not options:
            return Fraction(0)
        return 1 + sum(solve(known | {key}) for key in options) / len(options)
    return solve(frozenset())


def brute(counts, assignments, prices):
    """A subset is retained if it separates every candidate vector differing from the truth."""
    bad = {sum((x != y) << i for i, (x, y) in enumerate(zip(counts, candidate, strict=True)))
           for candidate in assignments}
    bad.discard(0)
    certs = [mask for mask in range(1 << len(counts)) if all(mask & change for change in bad)]
    return min(mask.bit_count() for mask in certs), min(
        sum(v for i, v in enumerate(prices) if (mask >> i) & 1) for mask in certs)


def example(catalog, assignment):
    return {key: prod(assignment[i] for i in term) for key, term in catalog.items()}


def ratios(n, optimum, actual, mean, width=None):
    require(optimum <= mean <= n and optimum <= actual <= n, "invalid certificate cost")
    if n > 1:
        require(2 * actual <= n * optimum, "deterministic ratio")
        require(4 * mean <= (n + 2) * optimum, "randomized ratio")
    if width:
        require(actual <= comb(width + optimum - 1, width) + optimum - 1, "bounded-width violation")


def compare(catalog, values, price):
    cert = probes.cheapest(catalog, values, price)
    selected = cert.positive + cert.zeros
    require(probes.recover(catalog, {name: values[name] for name in selected}) == values, "invalid optimum")
    return cert


def fractions(value):
    return [value.numerator, value.denominator]


def toy_cases():
    terms = [t for d in range(1, 4) for t in combinations(range(3), d)]
    hashes = sha256()
    hits = Counter()
    worst, worst_mean = Fraction(0), Fraction(0)
    for mask in range(1, 1 << len(terms)):
        catalog = {j: t for j, t in enumerate(terms) if (mask >> j) & 1}
        prices = {k: (13 * k + 5 * mask) % 19 for k in catalog}
        supports = {frozenset(x) for x in catalog.values()}
        levels = space.priorities(supports)
        policy, gap, active = space.schedule(supports)
        hits["catalogs"] += 1
        hits["separation_used"] += active
        grid = [list(example(catalog, x).values()) for x in product((0, Fraction(1, 2), 1, 2), repeat=3)]
        n = len(catalog)
        d = max(map(len, supports))
        for assignment in product((0, 1), repeat=3):
            values = example(catalog, assignment)
            oracle, weighted = brute(list(values.values()), grid, list(prices.values()))
            observed = compare(catalog, values, prices)
            require(gap <= oracle and observed.size == oracle and observed.cost(prices) == weighted,
                    "oracle differs from exhaustive calculation")
            require(all(levels[frozenset(catalog[k])] <= oracle for k in catalog if values[k]),
                    "separator degree too high")
            mean = expectation(catalog, values)
            paid = probes.run(catalog, values.__getitem__, priority=policy)
            require(probes.recover(catalog, paid) == values, "failed adaptive reconstruction")
            ratios(n, oracle, len(paid), mean, d)
            worst = max(worst, Fraction(len(paid), oracle))
            worst_mean = max(worst_mean, mean / oracle)
            hits["full_assignments"] += 1
            hits["subsets"] += 1 << n
            hashes.update(canonical([mask, assignment, oracle, weighted, list(paid), fractions(mean)]))
    return dict(summary=hits, transcript_sha256=hashes.hexdigest(),
                maximum=fractions(worst), maximum_expected=fractions(worst_mean))


def leaves(n):
    chain = tuple(range(n - 1))
    return {0: chain} | {i + 1: tuple(j for j in chain if j != i) + (n - 1 + i,) for i in chain}


def hidden_leaf(n):
    catalog = leaves(n)
    policy = space.priorities({frozenset(v) for v in catalog.values()})
    lengths, averages = [], []
    for hidden in range(1, n):
        values = {k: int(k == hidden) for k in catalog}
        cert = compare(catalog, values, dict.fromkeys(catalog, 1))
        require(cert.size == 2 and cert.zeros == (0,), "wrong hidden-leaf witness")
        depth = len(probes.run(catalog, values.__getitem__, priority=policy))
        mean = expectation(catalog, values)
        ratios(n, 2, depth, mean, n - 1)
        lengths.append(depth)
        averages.append(mean)
    require(max(lengths) == n and all(2 * x == n + 2 for x in averages), "missing sharp case")
    return dict(n=n, optimal=2, deterministic_worst=max(lengths), expected_each=fractions(averages[0]))


def complete(count, width):
    """The hidden support is last in the deterministic zero transcript."""
    catalog = dict(enumerate(combinations(range(count), width)))
    n = len(catalog)
    supports = {frozenset(t) for t in catalog.values()}
    priority = space.priorities(supports)
    require(len(set(priority.values())) == 1, "nonuniform level for complete family")
    level = next(iter(priority.values()))
    require(level == count - width + 1, "unexpected full-family separator")
    values = {k: int(k == n - 1) for k in catalog}
    cert = compare(catalog, values, dict.fromkeys(catalog, 1))
    paid = probes.run(catalog, values.__getitem__, priority=priority)
    require(cert.size == level and len(paid) == n and probes.recover(catalog, paid) == values, "hidden support")
    return dict(symbols=count, width=width, rows=n, optimal=level, last_positive_queries=len(paid),
                blind_position_mean=fractions(Fraction(n + 1, 2)))


def run(full):
    return dict(format="wd-product-probe-theory-v1", exhaustive=toy_cases(),
                leaves=[hidden_leaf(n) for n in range(2, 11 if full else 6)],
                complete=[complete(count, width) for count in range(3, 9 if full else 6)
                          for width in range(2, min(count, 5))])


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--small", action="store_true")
    print(json.dumps(run(not cli.parse_args().small), sort_keys=True, indent=2))
