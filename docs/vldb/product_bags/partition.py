"""Finest product partition of a bag with positive integer multiplicities."""

from collections import Counter
from dataclasses import dataclass
from math import prod


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def key(row, positions):
    return tuple(row[i] for i in positions)


def marginal(bag, columns):
    counts = Counter()
    for row, mass in bag.items():
        counts[key(row, columns)] += mass
    return counts


def product(bag, blocks):
    """Test independence of a partition without enumerating missing rows."""
    hist = [marginal(bag, block) for block in blocks]
    if prod(map(len, hist)) != len(bag):
        return False
    scale = sum(bag.values()) ** (len(blocks) - 1)
    for row, count in bag.items():
        if prod(h[key(row, b)] for h, b in zip(hist, blocks, strict=True)) != scale * count:
            return False
    return True


@dataclass(frozen=True)
class Decomposition:
    blocks: tuple
    calls: int
    widest_prefix: int
    joins: int
    variable_columns: int


def extend(previous, prefix, j):
    """Binary-search each old block coalescing with j. Keep the others intact."""
    calls = joins = 0

    def touches(group):
        nonlocal calls
        calls += 1
        left = tuple(i for block in group for i in block)
        used = set(left)
        right = tuple(i for i in range(j + 1) if i not in used)
        return not product(prefix, (left, right))

    kept = []
    block = [j]
    start = 0
    while start < len(previous):
        if not touches(previous[start:]):
            kept.extend(previous[start:])
            break
        lo, hi = start, len(previous)
        while hi != lo + 1:
            mid = (lo + hi) // 2
            if touches(previous[start:mid]):
                hi = mid
            else:
                lo = mid
        kept.extend(previous[start:lo])
        block.extend(previous[lo])
        joins += 1
        start = hi
    return [*kept, tuple(sorted(block))], calls, joins


def finest(bag, n):
    """Add one nonconstant column at a time. Count the binary tests."""
    require(type(n) is int and n > 0, "nonempty schema required")
    for row, mass in bag.items():
        require(len(row) == n and type(mass) is int and mass > 0, "invalid bag")
    constants, order = [], []
    for j in range(n):
        if len({row[j] for row in bag}) > 1:
            order.append(j)
        else:
            constants.append((j,))
    previous = []
    calls = joins = width = 0
    for j in range(len(order)):
        prefix = marginal(bag, order[: j + 1])
        previous, paid, added = extend(previous, prefix, j)
        calls += paid
        joins += added
        width = max(width, len(previous))
    factors = [tuple(order[i] for i in block) for block in previous]
    result = tuple(sorted([*constants, *factors]))
    require(joins + len(previous) == len(order), "incorrect contraction count")
    require(sorted(i for block in result for i in block) == list(range(n)), "lost columns")
    require(not bag or product(bag, result), "incorrect joint multiplicities")
    return Decomposition(result, calls, width, joins, len(order))
