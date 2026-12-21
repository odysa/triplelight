"""Deterministic families for the ordered gap diagnostic."""

from hashlib import sha256
from itertools import combinations, product

from .model import Instance

DOMAINS = ((1, 3), (2, 3), (3, 2))
DENSITIES = (1, 4, 7)
FAMILIES = ("exhaustive", "static", "serial", "alternating", "sparse", "mixed", "dense", "support")
TRAPS = (1, 2, 4, 16, 64)
STATIC = (1, 4, 16, 64, 1024)
KEYS = 128
REPLICATES = 6


def compositions(k):
    """Every contiguous grouping with the displayed list order."""
    for m in range(k):
        for cuts in combinations(range(1, k), m):
            ends = (0,) + cuts + (k,)
            yield tuple(b - a for a, b in zip(ends, ends[1:]))


def tiny():
    for n, w in DOMAINS:
        rows = tuple(tuple(i for i in range(w) if b >> i & 1) for b in range(1 << w))
        for k in range(1, 4):
            for args in product(rows, repeat=n + k):
                yield "exhaustive", Instance(args[:n], args[n:]), None


def static(length):
    primary = (tuple(range(2, 2 * length + 1, 2)),)
    return Instance(primary, (tuple(range(3, 2 * length + 2, 2)), ()))


def serial(n, groups):
    m = len(groups)
    row = tuple(range(1, m + 1))
    fixed = []
    for j, size in enumerate(groups, 1):
        missing = () if j == m else tuple(x for x in row if x != j)
        fixed.extend([missing] + [row] * (size - 1))
    return Instance((row,) * n, tuple(fixed))


def alternating(n, groups, length):
    """The last group must have at least two members.
    Empty extra primary postings still pay their mandatory startup.
    """
    if n < 2 or groups[-1] < 2:
        raise ValueError("need two primary cursors and a large final group")
    m = len(groups)
    primary = [[] for _ in range(n)]
    fixed = [[] for _ in range(sum(groups))]
    for j in range(length):
        a = j * (m + 3)
        owner = primary[j % 2]
        if j:
            owner.append(a)
        b = tuple(range(a + 2, a + 2 + m))
        owner.extend(b)
        offset = 0
        for i, size in enumerate(groups):
            if i == m - 1:
                fixed[offset].append(a + 1)
                fixed[offset + 1].append(a + m + 2)
                first = offset + 2
            else:
                fixed[offset].extend(t for t in b if t != b[i])
                first = offset + 1
            for q in range(first, offset + size):
                fixed[q].extend(b)
            offset += size
    fixed[-groups[-1]].append(length * (m + 3) + 1)
    return Instance(tuple(map(tuple, primary)), tuple(map(tuple, fixed)))


def traps():
    for length in STATIC:
        yield "static", static(length), (1, 1)
    for k in range(1, 7):
        for sizes in compositions(k):
            for n in (1, 2, 4):
                yield "serial", serial(n, sizes), sizes
            if sizes[-1] >= 2:
                for n, length in product((2, 4), TRAPS):
                    yield "alternating", alternating(n, sizes, length), sizes


def row(seed, i, density):
    """A deterministic Bernoulli subset with probability density/8."""
    bits = b"".join(sha256(f"flow-v1/{seed}/{i}/{j}".encode()).digest() for j in range(KEYS // 32))
    return tuple(x for x, b in enumerate(bits) if b % 8 < density)


def sampled():
    """Correlated gaps with controlled density, and an all-support control."""
    for n, k, r in product((1, 2, 4, 8), (2, 3, 5, 8), range(REPLICATES)):
        seed = f"{n}/{k}/{r}"
        primary = tuple(row(seed, i, DENSITIES[r % 3]) for i in range(n))
        for family, d in zip(FAMILIES[-4:-1], DENSITIES):
            # Remove a cyclic strip from each fixed posting. Strip
            # widths 1,4,16 ensure there is no jointly supported key.
            width = (1, 4, 16)[r // 2]
            fixed = tuple(tuple(x for x in row(seed, n + i, d) if (x // width) % k != i) for i in range(k))
            yield family, Instance(primary, fixed), None
        yield "support", Instance(primary, (tuple(range(KEYS)),) * k), None


def cases():
    yield from tiny()
    yield from traps()
    yield from sampled()


def groupings(family, instance, selected):
    k = len(instance.fixed)
    if family == "exhaustive":
        return list(compositions(k))
    if selected is not None:
        return [selected]
    return list(dict.fromkeys([(1,) * k, (2,) * (k // 2) + (1,) * (k % 2), (k,)]))
