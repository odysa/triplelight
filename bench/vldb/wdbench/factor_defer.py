"""Check delayed positioning by enumerating ordered live sets and posting supports."""

from bisect import bisect_left
from collections import Counter
from functools import lru_cache
from itertools import product
import json

from factor_scope import require


@lru_cache(maxsize=None)
def posting(live, support, point):
    """Measure an ordered seek by a distinct lower-bound interval.

    Each direct hit yields the exact degree without positioning. An
    unsuccessful point read leaves positioning for the next live key.
    """
    aligned = live & support
    keys = tuple(i for i in range(live.bit_length()) if live >> i & 1)
    terms = tuple(i for i in range(support.bit_length()) if support >> i & 1)
    ranks = tuple(bisect_left(terms, key) for key in keys)
    k = len(set(ranks))
    first = int(point and bool(keys))
    matches = hits = misses = seeks = 0
    head = -1
    sought = set()
    for key, rank in zip(keys, ranks, strict=True):
        if point:
            point = bool(support >> key & 1)
            hits += point
            misses += not point
        else:
            if head < key:
                require(rank not in sought)
                sought.add(rank)
                seeks += 1
                head = terms[rank] if rank < len(terms) else float("inf")
            point = head == key
        if point:
            matches |= 1 << key
    require(matches == aligned)
    x = aligned.bit_count()
    d = live.bit_count()
    if d:
        terminal = int(bool(support >> keys[-1] & 1))
        require(x + 1 - terminal <= k <= d)
        require(x <= seeks + hits <= k and hits + misses == first + x - terminal)
        require(2 * misses <= x + k + 2 * first - 1)
        require(x - hits <= (d + 1 - first) // 2)
    return k, x, seeks, misses, hits


def audit(live, postings):
    """Take the smallest common setup price and one occurrence per posting."""
    q = len(postings)
    d = live.bit_count()
    sums = [sum(col) for col in zip(*(posting(live, support, i % 2 == 1)
                                      for i, support in enumerate(postings)), strict=True)]
    k, x, seeks, misses, hits = sums
    ordered = 2 + k + x
    direct = 2 + q * d
    delayed = 2 + seeks + x + misses
    require(2 * delayed <= 3 * min(direct, ordered))
    require(2 * (delayed - 2) <= 3 * (direct - 2) + int(d % 2 == q % 2 == 1))
    require(2 * (delayed - 2) <= 3 * (ordered - 2))
    return delayed, direct, ordered, misses, hits


def exhaustive():
    totals = {}
    for q, bits in ((1, 8), (2, 5), (3, 4), (4, 3)):
        row = Counter()
        for live, *postings in product(range(1 << bits), repeat=q + 1):
            delayed, direct, ordered, misses, hits = audit(live, postings)
            best = min(direct, ordered)
            row["assignments"] += 1
            row["misses"] += misses
            row["hits"] += hits
            row["lower" if delayed < best else "equal" if delayed == best else "higher"] += 1
            row["order_one_less"] += int(ordered + 1 == direct)
            row["empty"] += int(live == 0)
            row["one"] += int(live.bit_count() == 1)
        totals[q] = dict(bits=bits, **row)
    return totals


if __name__ == "__main__":
    print(json.dumps(exhaustive(), indent=2, sort_keys=True))
