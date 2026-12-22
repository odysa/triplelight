"""Independent finite check of every legal mandatory POS subset in the frozen corpus."""
from collections import Counter
from itertools import combinations

from audit_pack import require


def constrained(bounds, trace, triples):
    """Subject minus rank is nondecreasing. Take its range over all known in-list rows."""
    lo, hi = bounds.lo, bounds.hi
    if hi - lo < 512:
        return None
    offsets = []
    for index, last_id in enumerate(trace[5::3], bounds.first):
        rank = min(256 * (index + 1), triples) - 1
        if lo <= rank < hi:
            offset = last_id - rank
            require(not offsets or offsets[-1] <= offset, "invalid sequence of rank differences")
            offsets.append(offset)
    require(offsets, "unobserved posting")
    return hi - lo, lo + min(offsets), hi - 1 + max(offsets)


def enumerate_plans(families, table, traces, triples):
    """Enumerate all arities 2..8. Explicitly test both possible sources of a tied minimum."""
    intervals = {k: constrained(table[k], trace, triples) for k, trace in traces.items()}
    counts = Counter()
    candidates = set()
    widths = []
    deficits = []
    for i, (_, keys) in enumerate(families):
        require(len(keys) <= 8, "outside finite enumeration")
        for size in range(2, len(keys)+1):
            for subset in combinations(keys, size):
                counts["tested"] += 1
                if not all(intervals.get(k) for k in subset):
                    counts["short_or_missing"] += 1
                    continue
                lo = max(intervals[k][1] for k in subset)
                hi = min(intervals[k][2] for k in subset)
                rows = [intervals[k][0] for k in subset]
                if max(rows) <= min(rows) * 16:
                    counts["balanced"] += 1
                    continue
                counts["skew"] += 1
                widths.append(max(0, hi//64 - lo//64 + 1))
                for k in subset:
                    n, first, last = intervals[k]
                    if n == min(rows):
                        candidates.add((i, table[k].lo))
                        deficits.append(2 * (last//64 - first//64 + 1) - n)
    require(widths and deficits, "no comparisons")
    return dict(counts=counts, placements=len(deficits), occurrences=len(candidates),
                min_common_words=min(widths), min_density_deficit=min(deficits),
                possible_widths=sum(w <= 1024 for w in widths),
                possible_densities=sum(d <= 0 for d in deficits)), candidates
