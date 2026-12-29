"""Test the ordered call decomposition independently of routing and shard sizes."""

from collections import Counter
from itertools import combinations
from math import comb


def passes(m, start):
    """Use an oldest-first memo. Zero denotes a blank."""
    row = list(start)
    trace = []
    for _ in range(3):
        calls = []
        for key in range(1, m + 1):
            if key in row:
                i = row.index(key)
                row[i], row[-1] = row[-1], row[i]
            else:
                calls.append(key)
                row.pop(0)
                row.append(key)
        trace.append(calls)
    assert set(range(1, m + 1)) <= set(row)
    return trace


def gap_checks(m, x, hits, present, first, second):
    """Check the superset of runs that could contribute a positive unit.

    Treat every absent rank older than the oldest resident as retained.
    Above that resident, absent targets must have been omitted. Subsets
    of the selected runs inherit the disjoint pairs and run ends.
    """
    oldest = min(present, default=m + 1)
    starts = [1] if x else []
    for y in second:
        if y in first and (y in present or y < oldest):
            assert y + 1 in hits
            starts.append(y + 1)

    if not starts:
        return
    pairs, ends, gaps = [], [], []
    for i, start in enumerate(starts):
        pairs.extend((1, x) if start == 1 else (start - 1, start))
        end = start
        while end + 1 in hits:
            end += 1
        assert end not in first and end not in second
        ends.append(end)
        if i:
            j = max(rank for rank in hits if rank < start)
            assert j + 3 <= start - 1
            for omitted in (j + 1, j + 2):
                assert omitted not in present and omitted > oldest
                assert omitted in first and omitted not in second
                gaps.append(omitted)

    assert len(set(pairs + gaps)) == 4 * len(starts) - 2 <= m
    assert len(set(ends + gaps)) == 3 * len(starts) - 2


def check_projection(m, row, trace):
    """Reconstruct all three call lists using initial positions and the cut."""
    first, second, third = trace
    position = {rank: slot for slot, rank in enumerate(row, 1) if rank}
    blanks = [slot for slot, rank in enumerate(row, 1) if rank == 0]
    missing = m - len(position)
    if not missing:
        assert not any(trace)
        return "full"

    initial_cut = blanks[missing - 1]
    early = max(row[:initial_cut])
    cut = initial_cut
    if 1 in position and row[-1] == 0:
        # The first swap moves a blank earlier. Ranks for the baseline
        # charge still refer to the original cut.
        new_blanks = sorted(blanks[:-1] + [position[1]])
        cut = new_blanks[missing - 1]
        assert cut <= initial_cut

    # Slot j survives until requested exactly when fewer than j misses
    # have occurred. Only the initial newest target can move before its turn.
    predicted = []
    for rank in range(1, m + 1):
        slot = position.get(rank, 0)
        if rank != 1 and rank == row[-1] and 1 in position:
            slot = position[1]
        if slot <= len(predicted):
            predicted.append(rank)
    assert predicted == first
    assert sum(map(len, trace)) == cut <= m

    hits = set(range(1, early + 1)) - set(first)
    active_hits = sorted(j for j in hits if j >= 2 and position[j] <= cut)
    x = row[-1] if 1 in hits else 0
    if not x or x in first:
        assert second == [j - 1 for j in active_hits]
        assert not third
        gap_checks(m, x, hits, position, first, second)
        return "early eviction" if x else "ordinary without swap of x"

    # In the late case the first pass consumes exactly 'missing' slots.
    # On pass two the ordinary losses consume the remaining slots through
    # the penultimate active blank, if that blank has not gone already.
    assert early < x < m
    assert len(first) == missing and first[-1] == m
    penultimate = blanks[missing - 2] if missing >= 2 else 0
    split_slot = max(missing, penultimate)
    left = [j - 1 for j in active_hits if position[j] <= split_slot]
    right = [j - 2 for j in active_hits if position[j] > split_slot]
    wrap = 0 in right
    if wrap:
        assert not left and right[0] == 0
        right = right[1:]
    assert second == left + [x - 1] + ([m] if wrap else [])
    assert third == right
    overlap = set(left).intersection(right)
    assert int(wrap) + len(overlap) <= 1
    if overlap:
        assert left[-1] == right[0]
    return "late"


def projections(h, m):
    """Every subset of target ranks in every order-preserving slot choice."""
    for count in range(m + 1):
        for ranks in combinations(range(1, m + 1), count):
            for slots in combinations(range(h), count):
                row = [0] * h
                for slot, rank in zip(slots, ranks, strict=True):
                    row[slot] = rank
                yield row


def main():
    counts = Counter()
    print("memo width, projected rows, rows calling on pass three, latest call pass")
    for h in range(1, 9):
        rows = third = last = 0
        for m in range(1, h + 1):
            for row in projections(h, m):
                calls = passes(m, row)
                counts[check_projection(m, row, calls)] += 1
                rows += 1
                third += bool(calls[2])
                last = max(last, sum(bool(batch) for batch in calls))
        assert rows == sum(comb(h + m, m) for m in range(1, h + 1))
        assert last == min(3, (h + 1) // 2)
        if h == 8:
            assert (rows, third) == (24309, 284)
        print(h, rows, third, last)
    print("all projections", counts.total())
    for name in sorted(counts):
        print(name, counts[name])


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("assertions required")
    main()
