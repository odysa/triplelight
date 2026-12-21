"""Minimax sign probes with free knowledge of label weights. No RDF parser or Rust dependencies."""
from functools import lru_cache
import json

from .sign_prefix import RULES, choice


def partitions(n, top):
    if n == 0:
        yield ()
    for first in range(min(top, n), 0, -1):
        for suffix in partitions(n-first, first):
            yield (first, *suffix)


def bin_bound(weights, rule):
    n = sum(weights)
    if rule == "exact":
        yes, no = n//2, (n-1)//2
    elif rule == "twice":
        yes = no = (n-1)//3
    else:
        raise ValueError("moving threshold has no fixed bins")
    total, possible = 0, 1
    for k, weight in enumerate(weights, 1):
        possible |= possible << weight
        total += weight
        start, end = max(0, total-no), min(yes, total)
        if start > end or not (possible >> start & ((1 << (end-start+1))-1)):
            return k
    raise AssertionError("the fully revealed sequence always forces a decision")


@lru_cache(maxsize=100_000)
def costs(rule, unread, yes=0, no=0):
    """Optimal adaptive worst cost and fixed descending worst cost."""
    n = yes + no + sum(unread)
    if choice(rule, n, len(unread), no, yes) is not None:
        return 0, 0
    options = []
    for i, w in enumerate(unread):
        if i and w == unread[i-1]:
            continue
        other = unread[:i] + unread[i+1:]
        left, forced_left = costs(rule, other, yes+w, no)
        right, forced_right = costs(rule, other, yes, no+w)
        options.append(1+max(left, right))
        if not i:
            descending = 1+max(forced_left, forced_right)
    return min(options), descending


@lru_cache(maxsize=50_000)
def fixed_guard(n, unread, possible=1):
    """All surviving sign assignments see the same next weight."""
    if not possible:
        return 0
    best = n+1
    for i, weight in enumerate(unread):
        if i and weight == unread[i-1]:
            continue
        rest = unread[:i] + unread[i+1:]
        revealed = n-sum(rest)
        # Bit p survives exactly if both p and revealed-p lie below
        # this step's stop threshold. No earlier survivor is resurrected.
        threshold = max((n+2)//3, (n-len(rest)+1)//2)
        start = max(0, revealed-threshold+1)
        permitted = ((1 << threshold)-1) & ~((1 << start)-1)
        remaining = (possible | (possible << weight)) & permitted
        best = min(best, 1+fixed_guard(n, rest, remaining))
    return best


def verify_family(maximum):
    checked = 0
    for a in range(5, maximum + 1):
        for units in range(a - 4):
            weights = (a, a-2, 2, 2, 2, 2, 2) + (1,)*units
            if costs("guard", weights) != (4,6) or fixed_guard(sum(weights), weights) != 6:
                raise AssertionError("adaptive family disagrees with the minimax model")
            checked += 1
        fixed_guard.cache_clear()
        costs.cache_clear()
    return dict(max_a=maximum, checked=checked, adaptive=4, fixed=6)


def audit(limit=20):
    checked = 0
    descending_gaps, adaptive_gaps = [], []
    for n in range(1, limit+1):
        for weights in partitions(n, n):
            checked += 1
            for rule in RULES:
                adaptive, descending = costs(rule, weights)
                if rule != "guard":
                    if not adaptive == descending == bin_bound(weights, rule):
                        raise AssertionError(f"fixed-bin mismatch {rule} {weights}")
                    continue
                fixed = fixed_guard(n, weights)
                if not adaptive <= fixed <= descending:
                    raise AssertionError("invalid ordering bounds")
                witness = dict(weights=weights, adaptive=adaptive, fixed=fixed, descending=descending)
                if fixed < descending:
                    descending_gaps.append(witness)
                if adaptive < fixed:
                    adaptive_gaps.append(witness)
        fixed_guard.cache_clear()
        costs.cache_clear()
    return dict(max_rows=limit, multisets=checked, fixed_bin_checks=2*checked, family=verify_family(20),
                descending_gaps=len(descending_gaps), adaptive_gaps=len(adaptive_gaps),
                first_descending_gap=next(iter(descending_gaps), None),
                first_adaptive_gap=next(iter(adaptive_gaps), None))


if __name__ == "__main__":
    print(json.dumps(audit(), sort_keys=True, indent=2))
