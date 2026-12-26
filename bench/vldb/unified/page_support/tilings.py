"""Construct tight witnesses. Coordinates below follow missing-axis order O,S,P."""

from itertools import product
from math import lcm, prod

from lift import scores


def points(shape):
    return product(*(range(n) for n in shape))


def witness(box, layout, weight, cap, target=7):
    """Check all requests and occurrences inside one explicit macro block."""
    seen = dict.fromkeys(points(box), 0)
    copies = 0
    cost = 0
    for widths, mask in layout:
        if prod(widths) != cap or any(n % w for n, w in zip(box, widths)):
            raise ValueError("nonintegral tiling")
        for start in product(*(range(0, n, w) for n, w in zip(box, widths))):
            touched = set()
            for delta in points(widths):
                item = tuple(a + b for a, b in zip(start, delta))
                if seen[item] & mask:
                    raise ValueError("duplicate obligation")
                seen[item] |= mask
                copies += 1
                for i in range(3):
                    if (1 << i) & mask:
                        touched.add((i, item[:i] + item[i + 1:]))
            cost += sum(weight[i] for i, _ in touched)
    if not all(bits == target for bits in seen.values()):
        raise ValueError("missing obligation")
    return copies - len(seen), cost


def transitions(weights, whole, rectangle):
    cap = 64
    single = ((cap, 1, 1), 1)
    layouts = (
        [(whole, 7)],
        [single, (rectangle, 6)],
        [single, ((1, cap, 1), 2), ((1, 1, cap), 4)],
    )
    unit = scores(weights, cap)
    results = {}
    for j in (0, 1):
        left = layouts[j]
        right = layouts[j + 1]
        common = []
        if j == 1:
            # The first family of line pages survives the transition.
            left, right = left[1:], right[1:]
            common = [single]
        box = tuple(lcm(*(w[i] for w, _ in left + right)) for i in range(3))
        block = prod(box)
        area = cap**3
        if any(cap % n for n in box) or block != cap**2:
            raise ValueError("incorrect macro tiling")
        count = area // block
        retained = 0
        if common:
            repeated, fee = witness((cap, 1, 1), common, weights, cap, 1)
            if repeated:
                raise ValueError("unexpected copy")
            retained = fee * (area // cap)
        low, high = (witness(box, choice, weights, cap, 6 if common else 7)
                     for choice in (left, right))
        if low[0] != 0 or high[0] != block:
            raise ValueError("copy increments")
        for i in range(count + 1):
            cost = (count - i) * low[1] + i * high[1] + retained
            copies = j * area + i * block
            predicted = (area - i * block) * unit[j] + i * block * unit[j + 1]
            if cap * cost != predicted or results.setdefault(copies, cost) != cost:
                raise ValueError("unmatched cost")
    return dict(weights=weights, budgets=len(results), step=cap**2,
                prices=[results[i * cap**3] for i in range(3)])


def examples():
    return [transitions(*spec) for spec in (
        ((1, 1, 1), (4, 4, 4), (1, 8, 8)),
        ((8, 1, 1), (16, 2, 2), (1, 8, 8)),
        ((64, 4, 1), (32, 2, 1), (1, 16, 4)),
    )]
