"""Select OPTIONAL bodies with a proof that every selected binding survives the omissions."""
from functools import lru_cache
from itertools import combinations

from .embedding import components, selected_atoms
from .grammar import Clause
from .transfer import NONE, all_of, best, distinct
from audit_pack import require


def skeleton(group, kept):
    """Only root children are promoted. Entire descendants of each child are omitted."""
    require(tuple(sorted(set(kept))) == kept and all(0 <= k < len(group.optional) for k in kept),
            "invalid root selection")
    atoms = selected_atoms(group, tuple((i,) for i in kept))
    return Clause(atoms) if atoms is not None else None


def subsets(n, maximum):
    for count in range(1, min(n, maximum) + 1):
        yield from combinations(range(n), count)
    for count in range(maximum + 1, n + 1):
        yield tuple(range(count))


def lifts(index, target, group, maximum=2):
    @lru_cache(maxsize=256)
    def witness(part):
        return distinct(index.witnesses(part, target, optional=False))

    result = NONE
    tried = rejected = 0
    for kept in subsets(len(group.optional), maximum):
        positive = skeleton(group, kept)
        tried += 1
        if positive is None:
            rejected += 1
            continue
        proof = all_of(witness(part) for part in components(positive))
        result = best(result, proof)
    return result, tried, rejected
