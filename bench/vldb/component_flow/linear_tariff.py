"""Finite tariffs and adversarial certificates for a growing bucket per arrival.

This concerns split visits, migrations and unsuccessful insertion lookups
only. All distinct symbols may share a truncated hash residue.
"""

from fractions import Fraction


def phase(n):
    if n < 1:
        raise ValueError("positive arrival count required")
    r = n.bit_length() - 1
    u = 1 << r
    return u, n - u, r


def inspections(n):
    u, s, r = phase(n)
    return 2 * u - 2 - r + s + sum(min(1 << j, s) for j in range(r))


def migrations(n):
    u, s, r = phase(n)
    return 2 * u - 2 - r + s + sum(max(0, s - u + (1 << j)) for j in range(r))


def eligible(u, s, r, q):
    # Number of arrivals before U that can save every earlier inspection
    # and visit the final partial phase at a loss of at most q migrations.
    t = u >> q
    count = 0
    for j in range(r):
        b = 1 << j
        count += min(b, max(0, s - t + b)) if b < t else min(s, b)
    return count


def tariff(n, a, b):
    """Exact maximum aH+bM over all arrival residues, without lookup costs."""
    u, s, r = phase(n)
    if min(a, b) < 0:
        raise ValueError("nonnegative prices required")
    charge = (a + b) * (2 * u - 2 - r + s)
    covered = 0
    for q in range(r + 1):
        count = eligible(u, s, r, q)
        charge += (count - covered) * max(0, a + b - b * q)
        covered = count
    return charge


def envelope(a, b):
    """Sharp supremum with a scalable word and unbounded n."""
    if min(a, b) < 0:
        raise ValueError("nonnegative prices required")
    return 2 * (a + b) + max(Fraction(0), Fraction(a - b, 3), Fraction(2 * a - 3 * b, 5))


def all_equal(n, h):
    """Split visits at common residue h by direct phase summation."""
    u, s, r = phase(n)
    full = sum((1 << j) + h % (1 << j) for j in range(r))
    return full + (u + h % u if h % u < s else 0)


def worst_equal(n):
    """S_n(h) and a maximizing residue using at most 1+floor(log2 n) candidates."""
    u, s, r = phase(n)
    if s == 0:
        return 2 * u - 2 - r, u - 1
    last = s - 1
    candidates = [last]
    for bit in range(r):
        if last >> bit & 1:
            # The first lower choice clears a 1, then takes every cheaper bit.
            candidates.append((last >> (bit + 1) << (bit + 1)) + (1 << bit) - 1)

    def score(x):
        return 2 * u - 1 + sum((r - i) * (x & (1 << i)) for i in range(r))

    return max((score(x), x) for x in candidates)


def probes(n):
    """Exact maximum for n distinct successful insertions, excluding anchor."""
    split, _ = worst_equal(n)
    return 3 * n - 2 + n * (n - 1) // 2 + split
