"""Ordered inputs for the registered FIFO grouping checks."""

from itertools import product

from .batch import Limits
from .model import Instance


def tiny():
    rows = ((), (0,), (1,), (0, 1))
    for n in range(1, 4):
        for h in range(1, n + 1):
            for k in (1, 2):
                for ready in product(*(range(i + 1, n + 1) for i in range(n))):
                    if tuple(sorted(ready)) != ready:
                        continue
                    for lists in product(rows, repeat=n + k):
                        yield Limits(ready, h), Instance(lists[:n], lists[n:])


def identical(n, active, k, pulses, terminal=False):
    pattern = tuple(range(0, 2 * pulses, 2))
    fixed = tuple(range(1, 2 * (pulses - terminal), 2))
    return Instance(tuple(pattern if i in active else () for i in range(n)), (fixed,) * k)


def parity(colors, k, pulses, terminal=False):
    """Mixed batches see every x. Pure batches usually start at y."""
    if k < 2 or pulses % 2:
        raise ValueError("need two postings and even pulse count")
    primary = tuple(
        () if color is None else tuple(4 * r + 2 * (r % 2 != color) for r in range(pulses))
        for color in colors
    )
    fixed = tuple(
        tuple(4 * r + (3 if r % 2 == j % 2 else 1) for r in range(pulses + 1 - terminal))
        for j in range(k)
    )
    return Instance(primary, fixed)


def alternating(m, offset, k):
    n = 2 * m + 2
    first = 2 * offset + 1
    ready = tuple(min(n, 2 * ((i + 1) // 2) + 2) for i in range(n))
    return Limits(ready, 3), identical(n, range(first, first + 3), k, 64)


def attack(lanes, cuts, k):
    """Construct a hidden instance after observing a deterministic rule."""
    h = lanes.width
    spans = tuple(lanes.spans(cuts))
    if h == 2 or k == 1:
        edge = cuts[0]
        return "pair", identical(lanes.n, (edge - 1, edge), k, 32)
    target = 4 if k == 2 and h >= 4 else 3
    for start in range(1, lanes.n - target + 2):
        if all(i in cuts for i in range(start, start + target - 1)):
            return "dense", identical(lanes.n, range(start - 1, start + target - 1), k, 32)
    colors = [None] * lanes.n
    color = 0
    for start, end in spans:
        if end - start >= 2:
            colors[start], colors[end - 1] = color, 1 - color
            color = 1 - color
    return "bridge", parity(colors, k, 32)


def pulses(h, k, q, terminal):
    if k == 1:
        n = 8 * h
        # The endpoints slide jointly through every offset. No edge
        # truncates them. Exactly one full-width phase batches them.
        for shift in range(h):
            active = (2 * h + shift, 3 * h + shift - 1)
            yield h, shift, identical(n, active, k, q, terminal)
        return
    for run in (h - 1, h):
        n = 8 * run
        for shift in range(run):
            colors = tuple(((i + shift) // run) % 2 for i in range(n))
            yield run, shift, parity(colors, k, q, terminal)


def witnesses(m, q, k):
    prefix = tuple(range(1, 2 * m, 2))
    low = 2 * m + 1
    high = 2 * m + 2 * q + 2
    middle = tuple(range(low + 1, high, 2))
    suffix = tuple(range(high + q, high + q + m))
    fixed = tuple(sorted((*(x + 1 for x in prefix + middle), low, high)))

    def placement(a, b):
        rows = tuple(prefix + body + suffix for body in (a, b))
        return Instance(rows, (fixed,) * k)

    return (
        placement(tuple(range(high, high + q)), middle),
        placement(middle, (low, *range(high, high + q - 1))),
    )
