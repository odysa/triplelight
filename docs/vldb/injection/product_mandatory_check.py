"""Independent finite-grid checks of hidden-price recovery and conditional mandatory labels."""
from collections import Counter, defaultdict
from hashlib import sha256
from itertools import combinations, product
import json
from math import prod
from random import Random

from . import product_blockers as blocker, product_mandatory as logic, product_prefix as policy
from .factor_span import require
from ..cardinality.capture import canonical


def amounts(group, assignment):
    return {k: prod(assignment[v] for v in row) for k, row in group.items()}


def signatures(rows, n, domain):
    return {tuple(amounts(rows, a).values()) for a in product(domain, repeat=n)}


def reduced(v, known):
    return tuple(v[i] for i in known)


def distinct(signatures, target):
    """Can a row be changed while all other values stay fixed?"""
    evidence = defaultdict(set)
    for vector in signatures:
        evidence[vector[:target] + vector[target+1:]].add(vector[target])
    return {v for v in signatures if len(evidence[v[:target] + v[target+1:]]) == 1}


def assignment_checks(group, binary, grid, checksum, stats):
    labels = list(group)
    omissions = {k: distinct(grid, k) for k in labels}
    for mask in range(1 << len(labels)):
        indices = [i for i in labels if mask >> i & 1]
        future = group.keys() - set(indices)
        classes = defaultdict(list)
        possibilities = defaultdict(list)
        for v in binary:
            classes[reduced(v, indices)].append(v)
        for v in grid:
            possibilities[reduced(v, indices)].append(v)
        for known, feasible in sorted(classes.items()):
            prior = dict(zip(indices, known, strict=True))
            result = logic.classify(group, prior)
            fixed = {k for k in future if len({t[k] for t in possibilities[known]}) == 1}
            require(result.implied == fixed, "inference differs from grid")
            guaranteed = {v for k in indices if prior[k] for v in group[k]}
            for positive, found in ((True, result.omittable_positive), (False, result.omittable_zero)):
                expected = {k for k in future - fixed
                            if any(bool(v[k]) == positive and v in omissions[k] for v in feasible)}
                require(expected == found.keys(), "wrong omission sign")
                for k, witness in found.items():
                    active = guaranteed | witness
                    v = tuple(2 ** len(row) if active.issuperset(row) else 0 for row in group.values())
                    require(v in feasible and bool(v[k]) == positive and v in omissions[k],
                            "bad activating witness")
            compulsory = {k for k in future if all(v not in omissions[k] for v in feasible)}
            require(result.necessary == compulsory, "mandatory discrepancy")
            stats.update(transcripts=1, labels=len(future), necessary=len(compulsory), inferred=len(fixed),
                         optional=len(result.optional))
            checksum.update(canonical([group, prior, sorted(compulsory), sorted(fixed)]))


def closure_checks(group, binary, checksum, stats):
    universal = True
    for truth in sorted(binary):
        first, second = (policy.prefix(group, {}, truth.__getitem__, reverse=r) for r in (False, True))
        require(first.purchased == second.purchased and first.inferred == second.inferred
                and first.unresolved == second.unresolved, "different mandatory closures")
        require(all(truth[i] == v for i, v in first.inferred.items()), "wrong inferred value")
        stats.update(completions=1, stalled=bool(first.unresolved), probes=len(first.purchased))
        universal &= not first.unresolved
        checksum.update(canonical([group, truth, sorted(first.purchased), sorted(first.inferred)]))
    require(universal == policy.star_forest(group), "star criterion failed")
    stats.update(catalogs=1, universal=universal)


def grid(n, unary, verify):
    terms = list(combinations(range(n), 2))
    if unary:
        terms.extend((x,) for x in range(n))
    stats = Counter()
    checksum = sha256()
    for mask in range(1, 1 << len(terms)):
        group = dict(enumerate(t for j, t in enumerate(terms) if mask >> j & 1))
        binary = signatures(group, n, (0, 2))
        if verify:
            values = signatures(group, n, (0, 1, 2, 4))
            assignment_checks(group, binary, values, checksum, stats)
        closure_checks(group, binary, checksum, stats)
    return dict(variables=n, unary=unary, exhaustive_transcripts=verify,
                checks=stats, transcript_sha256=checksum.hexdigest())


def boolean_check(clauses):
    graph, target = blocker.construct(clauses)
    route = blocker.satisfy(clauses)
    result = logic.classify(graph.rows, graph.prior)
    require((target in result.omittable_positive) == (route is not None), "3-CNF discrepancy")
    require((target in result.necessary) == (route is None), "mandatory complement")
    chosen = blocker.assignment(graph, route)
    values = amounts(graph.rows, chosen)
    require(all(values[k] == n for k, n in graph.prior.items()), "inconsistent assignment")
    if route is not None:
        open_path = {row for k, row in graph.rows.items() if k != target and values[k]}
        source, goal = graph.rows[target]
        reach = {source}
        while True:
            extended = reach | {v for edge in open_path if not reach.isdisjoint(edge) for v in edge}
            if extended == reach:
                break
            reach = extended
        require(goal in reach, "missing positive path")
    return dict(satisfiable=route is not None, labels=len(graph.rows),
                variables=len(graph.color), **result.stats)


def formulas():
    rng = Random(4351)
    digest = sha256()
    stats = Counter()
    hard = 0
    cases = [[(1, 1, 1)], [(1, 1, 1), (-1, -1, -1)],
             [(1, 2, 1), (-2, -1, 2), (-1, -2, -1)]]
    clauses = list(product((1, 2, -1, -2), repeat=3))
    cases += [rng.choices(clauses, k=rng.randint(1, 4)) for _ in range(32)]
    for c in cases:
        result = boolean_check(c)
        key = "yes" if result["satisfiable"] else "no"
        stats[key] += 1
        stats.update({k: v for k, v in result.items() if k != "satisfiable"})
        hard = max(hard, result["rank_systems"])
        digest.update(canonical([c, result]))
    return dict(checks=stats, maximum_solves=hard, transcript_sha256=digest.hexdigest())


def panel():
    return dict(format="product-mandatory-v1", complete=[grid(3, True, True), grid(4, False, True),
                                                       grid(4, True, False)], reductions=formulas())


if __name__ == "__main__":
    print(json.dumps(panel(), sort_keys=True, indent=2))
