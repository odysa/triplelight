"""Candidate minimax p for the V20 constant conditional-exposure family."""

from fractions import Fraction
from itertools import product

from .model import Instance


def policy(n, k):
    if n == 1 or k == 1:
        return Fraction(0), Fraction(k + 1, 2)
    if n == 2:
        return Fraction(1, 2), Fraction(2 * k + 3, 4)
    if k == 2:
        return Fraction(1, 3), 2 - Fraction(2, 3 * (n + 2))
    p = Fraction(k, 2 * k + 3)
    return p, (k + 2 - p) / 2


def freeze(primary, fixed):
    return Instance(tuple(map(tuple, primary)), tuple(map(tuple, fixed)))


def alternating(n, k, count, owners):
    """Alternate groups of owners at every crossing. A unique miss
    leaves the prior winner visible and redundant. Omit the first a.
    """
    primary = [[] for _ in range(n)]
    fixed = [[] for _ in range(k)]
    for j in range(count):
        a = 3 * j
        owner = j % 2
        for i in range(owners):
            if int(i >= owners // 2) == owner:
                if j:
                    primary[i].append(a)
                primary[i].append(a + 2)
        for i, row in enumerate(fixed):
            if i != owner:
                row.extend((a + 1, a + 2))
    fixed[(count - 1) % 2].append(count * 3 + 1)
    return freeze(primary, fixed)


def sponsor(n, k, count, q):
    """Incoming crossing into q owners followed by one solitary owner.
    Fixed witness alternates. All other postings agree on the short gap.
    """
    primary = [[] for _ in range(n)]
    fixed = [[] for _ in range(k)]
    for j in range(count):
        start = j * (2 * q + 4)
        h = start + q
        s = h + 1 + q
        b = range(h + 1, s)
        for i, x in enumerate(b):
            if j:
                primary[i].append(start + i)
            primary[i].append(x)
        primary[q].extend((s + 1, s + 2))
        for i, row in enumerate(fixed):
            if i != j % 2:
                row.append(h)
                row.extend(b)
                row.append(s + 2)
            else:
                row.append(s)
    fixed[(count - 1) % 2].append(count * (2 * q + 4) + q)
    return freeze(primary, fixed)


def repeat(k, count):
    """Repeated two-owner moves with two opportunities to omit a posting."""
    primary = [[], []]
    fixed = [[] for _ in range(k)]
    for j in range(count):
        c = 5 * j
        primary[0].extend((c, c + 2))
        primary[1].extend((c + 1, c + 3))
        fixed[0].append(c + 4)
        for row in fixed[1:]:
            row.append(c + 2)
    return freeze(primary, fixed)


def examples():
    for n, k, length in product((2, 3, 4, 5, 8), (2, 3, 4, 6, 9), (2, 4, 16, 64, 256)):
        yield "owners", length, alternating(n, k, length, n)
        if n > 2:
            yield "single", length, alternating(n, k, length, 2)
            yield "sponsor", length, sponsor(n, k, length, n - 1 if k == 2 else 2)
        else:
            yield "repeat", length, repeat(k, length)


def formulas(name, n, k, length, p):
    """Exact online expectation, upper bound on clipped, exact whole
    where all whole choices are forced, and limiting online lower ratio.
    """
    if name in ("single", "owners"):
        d = 2 if name == "single" else n
        whole = n + length + d * (length - 1) + (d + 1) // 2
        charged = whole + length * (k - 1) - (length - 1) * p
        baseline = n + length * (2 + d) // 2
        limit = 2 * (k + d - p) / (2 + d)
        return charged, baseline, whole, limit
    if name == "sponsor":
        q = n - 1 if k == 2 else 2
        rate = 2 * k + 2 * q + 1 + (k - 1) * p
        return n + length * rate + p - q, n + length * (q + 3), None, rate / (q + 3)
    if name == "repeat":
        rate = k + 2 + (k + 1) * p - p * p
        return n + k + 2 + (length - 1) * rate, n + 3 * length, None, rate / 3
    raise ValueError("unregistered adversary")
