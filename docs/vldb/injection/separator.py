"""Exact composition of lower-bound tables over fixed lexical separators."""
from collections import defaultdict
from functools import cache

from .embedding import match, verify
from .grammar import Clause
from .transfer import NONE, Bound, all_of, best, distinct, plus


def project(terms, names):
    return tuple((k, v) for k, v in terms if k in names)


def cells(index, query, target, keys):
    groups = defaultdict(list)
    for source in sorted(index.candidates(query)):
        if source == target:
            continue
        facts = index.facts[source]
        for proof in match(query, facts, optional=False, fixed=keys):
            verify(query, facts, proof)
            fixed = project(proof.terms, keys)
            groups[fixed].append(Bound(index.rows[source], "witness", (source, proof)))
    return {values: distinct(items) for values, items in groups.items()}


def join(left, right, inside, shared):
    """Natural join on separator terms. Collapse only disjoint cells."""
    by_key = defaultdict(list)
    for key, proof in left.items():
        by_key[project(key, shared)].append((key, proof))
    combinations = defaultdict(list)
    for right_key, right_proof in right.items():
        for left_key, left_proof in by_key.get(project(right_key, shared), ()):
            parent = tuple(sorted(set(project(left_key, inside)) | set(project(right_key, inside))))
            combinations[parent].append(all_of((left_proof, right_proof)))
    return {key: plus(group, "cells") for key, group in combinations.items()}


def solve(index, branch, target, maximum=6):
    """The boundary of a subset depends only on its complement in this branch."""
    atoms = branch.required
    n = len(atoms)
    if n < 2 or n > maximum:
        return NONE
    all_bits = (1 << n) - 1

    @cache
    def group(bits):
        return Clause(tuple(a for i, a in enumerate(atoms) if bits & (1 << i)))

    @cache
    def table(bits):
        subset = group(bits)
        boundary = subset.names & group(all_bits ^ bits).names
        result = cells(index, subset, target, boundary)
        first = bits & -bits
        u = (bits - 1) & bits
        while u:
            v = bits ^ u
            if u & first:
                left = table(u)
                if left:
                    right = table(v)
                    if right:
                        common = group(u).names & group(v).names
                        for key, proof in join(left, right, boundary, common).items():
                            result[key] = best(result.get(key, NONE), proof)
            u = (u - 1) & bits
        return result

    answer = table(all_bits).get((), NONE)
    table.cache_clear()
    group.cache_clear()
    return answer
