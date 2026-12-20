"""Exact offline allocation for frame-level benefits from zero, one or two reads."""

from itertools import accumulate


def prefixes(values):
    return list(accumulate(values, initial=0))


def maxima(single, paired):
    """Maximize single[k-j]+paired[j] at every cap k. The first array is concave."""
    n = len(single) + len(paired) - 1
    splits = [0] * n
    values = [0] * n

    def solve(low, high, left, right):
        if low >= high:
            return
        k = (low + high) // 2
        start = max(left, k + 1 - len(single))
        stop = min(right, k)
        # The smallest maximizing j is nondecreasing in k. For j' > j,
        # single[k-j'] - single[k-j] is nondecreasing in k by concavity.
        j = max(range(start, stop + 1), key=lambda i: single[k - i] + paired[i])
        values[k] = single[k - j] + paired[j]
        splits[k] = j
        solve(low, k, left, j)
        solve(k + 1, high, j, right)

    solve(0, n, 0, len(paired) - 1)
    return values, splits


def increasing(items):
    """Each item has second gain strictly greater than first. Sort by pair total."""
    items.sort(key=lambda item: -(item[1] + item[2]))
    n = len(items)
    sizes = prefixes(a + b for _, a, b in items)
    best_unused = list(accumulate(range(n - 1, -1, -1),
                                 lambda i, j: i if items[i][1] > items[j][1] else j))[::-1]
    values = [0]
    choices = [(0, None)]
    smallest = 0
    for k, (_, _, b) in enumerate(items):
        # Two half-used items can be replaced by completing the one with
        # larger first gain. Thus at most one half-used item is needed.
        if b < items[smallest][2]:
            smallest = k
        unused = best_unused[k]
        add = sizes[k] + items[unused][1]
        remove = sizes[k + 1] - items[smallest][2]
        if add >= remove:
            choices.append((k, items[unused][0]))
        else:
            choices.append((k + 1, items[smallest][0]))
        choices.append((k + 1, None))
        values.extend([max(add, remove), sizes[k + 1]])
    return values, choices


class Allocation:
    """O(n log n) time and O(n) space for all caps, plus O(n) per requested plan."""

    def __init__(self, gains):
        self.count = len(gains)
        self.units = []
        self.pairs = []
        for i, (a, b) in enumerate(gains):
            if min(a, b) < 0:
                raise ValueError("expected nonnegative marginal gains")
            if a >= b:
                self.units.extend([(a, i), (b, i)])
            else:
                self.pairs.append((i, a, b))
        # Stable ties keep a first increment ahead of the second for that frame.
        self.units.sort(key=lambda item: -item[0])
        single = prefixes(value for value, _ in self.units)
        paired, self.choices = increasing(self.pairs)
        self.values, self.splits = maxima(single, paired)

    def plan(self, cap):
        if not 0 <= cap <= 2 * self.count:
            raise ValueError("cap outside allocation domain")
        selected = [0] * self.count
        paired = self.splits[cap]
        for _, i in self.units[:cap - paired]:
            selected[i] += 1
        prefix, half = self.choices[paired]
        for i, _, _ in self.pairs[:prefix]:
            selected[i] = 2
        if half is not None:
            selected[half] = 1
        return selected


def relaxed_twice(gains):
    """Twice the concave relaxation. Replace each increasing pair by its chord."""
    units = []
    for a, b in gains:
        units.extend([2 * a, 2 * b] if a >= b else [a + b, a + b])
    return prefixes(sorted(units, reverse=True))
