#!/usr/bin/env python3
"""Finite checks of the logical frame bound in packed_multi.md, using no engine code."""

from bisect import bisect_left
from itertools import groupby, product
import json


def batches(size):
    """All ordered, disjoint candidate subsets split into nonempty batches."""
    for state in product(range(3), repeat=size):
        groups = []
        for value, flag in enumerate(state, 1):
            if flag == 2:
                groups.append([])
            if flag:
                if not groups:
                    break
                groups[-1].append(value)
        else:
            yield tuple(tuple(group) for group in groups)


def windows(batch, fences, width):
    found = set()
    words = 0
    for _, group in groupby(batch, lambda x: x // width):
        ids = list(group)
        lo = bisect_left(fences, ids[0])
        end = min(len(fences), bisect_left(fences, ids[-1]) + 1)
        if end > lo + 2:
            raise AssertionError((batch, fences, ids))
        found.update(range(lo, end))
        words += 1
    span = max(found) - min(found) + 1 if found else 0
    return found, words, span


def check(size=7, block=2, width=2):
    if width > block:
        raise ValueError("the word must fit in one full frame")
    partitions = list(batches(size))
    unique = sorted({batch for groups in partitions for batch in groups})
    checked = 0
    both_tight = 0
    max_overlap = 0
    replay_total = 0
    for mask in range(1, 1 << size):
        data = [x for x in range(1, size + 1) if mask & (1 << (x - 1))]
        for left in range(block):
            # A final physical block can be short, or end with rows
            # outside this prefix. Both possibilities affect its fence.
            for trailing in range(1 + int((left + len(data)) % block != 0)):
                physical = [0] * left + data + [size + 1] * trailing
                fences = [physical[i:i + block][-1] for i in range(0, len(physical), block)]
                stats = {}
                for batch in unique:
                    found, words, span = windows(batch, fences, width)
                    actual = {(left + i) // block for i, x in enumerate(data) if x in batch}
                    if actual - found:
                        raise AssertionError((data, left, trailing, batch, actual, found))
                    stats[batch] = found, words, span
                for groups in partitions:
                    visits = words = sweep = 0
                    last = None
                    seen = set()
                    for batch in groups:
                        found, live, span = stats[batch]
                        visits += len(found)
                        if found:
                            replay = {last} if last == min(found) else set()
                            if (seen & found) != replay:
                                raise AssertionError((groups, seen, found))
                            seen.update(found)
                            replay_total += len(replay)
                            last = max(found)
                        words += live
                        sweep += span
                    limit = len(fences) + max(0, len(groups) - 1)
                    if len(seen) > min(len(fences), 2 * words):
                        raise AssertionError((groups, seen, words))
                    if sweep > limit or visits > min(limit, 2 * words):
                        raise AssertionError((data, left, trailing, groups, visits, words, sweep))
                    checked += 1
                    max_overlap = max(max_overlap, visits - len(fences))
                    both_tight += int(visits == limit == 2 * words and len(groups) > 1)
    return dict(domain=size, word=width, block=block, partitions=len(partitions),
                cases=checked, saved_by_carry=replay_total, both_bounds_tight=both_tight, max_repeat_visits=max_overlap)


if __name__ == "__main__":
    print(json.dumps(check(), sort_keys=True))
