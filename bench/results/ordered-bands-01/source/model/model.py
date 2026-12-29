"""Check the four-lane factor schedule against fully materialized stable order.

No engine or Rust source is executed. Physical IDs run in reverse lexical
order. Zero represents an absent lane and is never a published binding.
"""

from collections import Counter, defaultdict
from itertools import groupby, product


def validate(groups, width):
    entries = [(row, group) for group in sorted(groups) for row in groups[group]]
    assert entries
    owners, varied = set(), set()
    for lane in range(width):
        values = {word[lane] for word, _ in entries}
        if 0 not in values:
            owners.add(lane)
        else:
            assert values == {0}
        if len(values) > 1:
            varied.add(lane)
    return entries, owners, varied


def run(left, right, support, desc, show, *, materialize=True):
    """Each input group is a nonempty bag of full-width partial tuples."""
    width = len(desc)
    assert 1 <= width <= 4 and 1 <= len(show) <= 4
    assert set(left) == {i for i, _ in support}
    assert set(right) == {j for _, j in support}
    outer_entries, left_columns, outer_varying = validate(left, width)
    inner_entries, right_columns, inner_varying = validate(right, width)
    assert left_columns | right_columns == set(range(width))
    assert not ((outer_varying | inner_varying) & left_columns & right_columns)
    for k in left_columns & right_columns:
        assert outer_entries[0][0][k] == inner_entries[0][0][k]
    names = sorted({x for row, _ in outer_entries + inner_entries for x in row if x}, reverse=True)
    rank = {x: k for k, x in enumerate(names)}
    d = len(names)

    def order(row):
        return tuple((d - 1 - rank[x] if desc[k] else rank[x]) if x else 0 for k, x in enumerate(row))

    def visible(word):
        return tuple(word[k] for k in show)

    total = sum(len(left[i]) * len(right[j]) for i, j in support)
    if materialize:
        all_rows = [
            tuple(x or y for x, y in zip(u, v, strict=True))
            for i, j in sorted(support)
            for u in left[i]
            for v in right[j]
        ]
        assert all(all(row) for row in all_rows)
        oracle = [visible(row) for row in sorted(all_rows, key=order)]
    first_left, first_right = min(outer_varying, default=width), min(inner_varying, default=width)
    swap = (
        first_left > first_right or first_left == first_right and len(outer_entries) < len(inner_entries)
    )
    if swap:
        outer_entries, inner_entries, outer_varying, inner_varying = (
            inner_entries,
            outer_entries,
            inner_varying,
            outer_varying,
        )
        support = {(j, i) for i, j in support}
    stats = Counter(rows=total, inner=len(inner_entries), outer=len(outer_entries), distinct=d)
    if len(inner_entries) > 128:
        assert materialize
        stats["capacity"] = 1
        # Previously tested weighted fallback, modeled by full-key counts.
        counted = Counter(all_rows)
        answer = [visible(row) for row in sorted(counted, key=order) for _ in range(counted[row])]
        assert answer == oracle
        return answer, stats
    alternate = outer_varying == {0, 2} and inner_varying == {1, 3}
    cut = min(inner_varying, default=width)
    a = sorted(outer_entries, key=lambda entry: (order(entry[0]), entry[1]))
    b = sorted(inner_entries, key=lambda entry: (order(entry[0]), entry[1]))
    if alternate and d * d <= len(a):
        # Stable counting by the two directed ranks, independent of group IDs.
        physical = sorted(outer_entries, key=lambda entry: entry[1])
        addresses = [order(row)[0] * d + order(row)[2] for row, _ in physical]
        counts = [0] * (d * d)
        for address in addresses:
            counts[address] += 1
        start = 0
        for i, n in enumerate(counts):
            counts[i], start = start, start + n
        scattered = [None] * len(a)
        for address, entry in zip(addresses, physical, strict=True):
            scattered[counts[address]] = entry
            counts[address] += 1
        assert scattered == a
        stats["bins"] = d * d
    labels = [row[:2] if alternate else row for row, _ in b]
    band = [0]
    for x, y in zip(labels, labels[1:]):
        band.append(band[-1] + int(x != y))
    enabled = defaultdict(int)
    by_inner = defaultdict(int)
    for pos, (_, j) in enumerate(b):
        by_inner[j] |= 1 << pos
    for i, j in support:
        enabled[i] |= by_inner[j]
    classes = [
        (word, [enabled[i] for _, i in group]) for word, group in groupby(a, key=lambda entry: entry[0])
    ]
    answer = []
    buckets = defaultdict(list)
    pending = False

    def send(word, copies):
        assert copies > 0
        stats["runs"] += 1
        answer.extend([word] * copies)

    for z, (word, masks) in enumerate(classes):
        more = z + 1 < len(classes) and word[:cut] == classes[z + 1][0][:cut]
        stats["mixed"] += int(len(set(masks)) > 1)
        stats["leaders"] += 1
        counts = Counter()
        for active, n in Counter(masks).items():
            while active:
                low = active & -active
                counts[low.bit_length() - 1] += n
                active -= low
        for pos, copies in sorted(counts.items()):
            other = b[pos][0]
            if pending or more:
                projected = visible(tuple(x | y for x, y in zip(word, other, strict=True)))
                queue = buckets[band[pos]]
                stats["queued"] += 1
                if queue and queue[-1][0] == projected:
                    queue[-1][1] += copies
                else:
                    queue.append([projected, copies])
            else:
                partial = tuple(x | y for x, y in zip(visible(word), visible(other), strict=True))
                send(partial, copies)
                stats["direct"] += 1
        if pending and not more:
            stats["batches"] += 1
            stats["buckets"] += len(buckets)
            stats["peak_live"] = max(stats["peak_live"], sum(map(len, buckets.values())))
            for slot in sorted(buckets):
                for key, n in buckets[slot]:
                    send(key, n)
            buckets.clear()
        pending = more
    assert not pending and not buckets
    assert len(answer) == total
    if materialize:
        assert answer == oracle, (left, right, support, desc, show, answer, oracle)
    return answer, stats


def exhaustive():
    totals = Counter()
    templates = (((1, 1), (1, 2), (1, 1)), ((2, 1), (1, 1)))
    for n in range(1, 5):
        for ownership in product("LR=", repeat=n):

            def side(label):
                return {
                    i: [
                        tuple(
                            3 if c == "=" else 0 if c != label else pair[ownership[:k].count(c) % 2]
                            for k, c in enumerate(ownership)
                        )
                        for pair in group
                    ]
                    for i, group in enumerate(templates)
                }

            u, v = side("L"), side("R")
            for flags, bits, flip in product(range(1 << n), range(1, 16), [0, 1]):
                desc = tuple(bool(flags & (1 << k)) for k in range(n))
                edges = {(i, j) for i in range(2) for j in range(2) if bits & (1 << (2 * i + j))}
                left = {i: u[i] for i, _ in edges}
                right = {j: v[j] for _, j in edges}
                show = [k for k in reversed(range(n)) if bits & (1 << k)] or [0]
                if flip:
                    left, right, edges = right, left, {(j, i) for i, j in edges}
                    show = [0] * n if flags == 0 else list(range(n))
                _, stats = run(left, right, edges, desc, show)
                totals["instances"] += 1
                totals["rows"] += stats["rows"]
                totals["buffered"] += int(bool(stats["queued"]))
                totals["mixed"] += int(bool(stats["mixed"]))
                totals["dense"] += int(bool(stats["bins"]))
    assert totals["instances"] == 46620 and totals["dense"] > 0
    return dict(sorted(totals.items()))


def edges():
    # The first visible b appears again after a different visible b.
    # Combining nonconsecutive rows or treating b as part of the a address is wrong.
    left = {0: [(7, 0, 6, 0)], 1: [(7, 0, 5, 0)], 2: [(7, 0, 4, 0)], 3: [(6, 0, 3, 0)]}
    right = {0: [(0, 7, 0, 2)], 1: [(0, 7, 0, 1)], 2: [(0, 6, 0, 1)]}
    support = {(0, 0), (1, 1), (2, 0), (3, 2)}
    truth, stats = run(left, right, support, [False] * 4, [3])
    assert truth == [(2,), (1,), (2,), (1,)] and stats["runs"] == 4
    assert [truth[i] for i in [0, 2, 1, 3]] != truth
    # Sparse positions include physical bit 127. Every a is a separate band.
    left = {0: [(5, 0, 1, 0), (5, 0, 2, 0)], 1: [(6, 0, 1, 0)]}
    for n in (127, 128, 129):
        right = {i: [(0, i + 1, 0, 2 + i % 3)] for i in range(n)}
        support = {(0, i) for i in range(n)} | {(1, n - 1)}
        _, stats = run(left, right, support, [True] * 4, [2, 3, 0, 2])
        assert stats["capacity"] == int(n == 129)
        if n <= 128:
            assert stats["buckets"] == n and stats["queued"] == 2 * n
    print("Hidden-order counterexample, nonconsecutive repeats and 127/128/129 slots passed.")


if __name__ == "__main__":
    print(exhaustive())
    edges()
