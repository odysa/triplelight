"""Independent checks for the bit-probe bounds in directory-joint.md."""

from collections import Counter
from itertools import combinations, combinations_with_replacement, product
from math import expm1, isclose, log, log1p, log2

from .directory_rate import require


def entropy(x):
    return -sum(u * log2(u) for u in (x, 1 - x) if u)


def divergence(x, p):
    return -entropy(x) - x * log2(p) - (1 - x) * log2(1 - p)


def price(c, mu):
    """Evaluate the dual at its stationary one-address optimum."""
    p = 1 / c
    rho = 1 / (1 + mu)
    beta = -expm1(rho * log1p(-p) + (rho - 1) * log(2))
    return (divergence(beta, p) + mu * (1 - entropy(beta))) / beta


def dual():
    blocks = 0
    for c, mu in product((3, 4, 5, 8, 16, 64, 256), (1 / 16, 1 / 4, 1, 4, 16)):
        coefficient = price(c, mu)
        require(0 < coefficient < log2(c / 2), "exceptional group price")
        for k in range(1, 65):
            y = c ** -k
            rho = 1 / (1 + mu)
            q = (y * 2 ** (k * coefficient)) ** rho + (1 - y) ** rho
            require(q <= 2 ** (1 - rho) + 1e-10, "ordinary group partition function")
            require(k != 1 or isclose(q, 2 ** (1 - rho)), "dual equality")
            for a in (y / 2, y, 1 / 3, 0.5, 0.75, 1):
                cost = divergence(a, y) if a > y else 0
                require(cost + mu * (1 - entropy(a)) + 1e-10 >= k * a * coefficient,
                        "ordinary group price")
            blocks += 1
    return blocks


def partitions(n, cells=(0,)):
    """Rank columns up to relabeling, on n payloads, with at most three ranks."""
    if len(cells) == n:
        yield cells
    else:
        for v in range(min(3, max(cells) + 2)):
            yield from partitions(n, cells + (v,))


def terminals(words, column):
    """A one-bit decoder can stop on any subset of monochromatic branches."""
    yield (None, 0, (0,) * len(words))
    for address in (0, 1):
        branch = [(x >> address) & 1 for x in words]
        options = sum(1 << j for j in (0, 1)
                      if len({v for v, b in zip(column, branch, strict=True) if b == j}) == 1)
        for stops in range(1, 4):
            if stops & options == stops:
                yield (address, stops, tuple((stops >> b) & 1 for b in branch))


def one_bit():
    """All complete assignments for three ternary ranks on 3 or 4 two-bit payloads."""
    seen = Counter()
    mus = {mu: price(3, mu) for mu in (0.125, 1, 8)}
    for n in (3, 4):
        for words in combinations(range(4), n):
            columns = list(partitions(n))
            rules = {col: list(terminals(words, col)) for col in columns}
            deficit = 3 * log2(3) - log2(n)
            for cols in combinations_with_replacement(columns, 3):
                if len(set(zip(*cols, strict=True))) != n:
                    continue
                seen["classes"] += 1
                for plan in product(*(rules[col] for col in cols)):
                    t = min(map(sum, zip(*(hits for _, _, hits in plan), strict=True)))
                    seen["plans"] += 1
                    seen["productive"] += bool(t)
                    if not t:
                        continue
                    signs = [[mask for bit, mask, _ in plan if bit == address and mask != 3]
                             for address in (0, 1)]
                    seen["mixed"] += any(len(set(values)) == 2 for values in signs)
                    seen["shared"] += any(len(values) > len(set(values)) for values in signs)
                    for mu, fee in mus.items():
                        require(deficit + mu * (2 - log2(n)) + 1e-10 >= t * fee,
                                "class violated (5)")
    return seen


def trees(width):
    """All saturated two-level trees up to relabeling the three fast ranks."""
    for first in range(width):
        rest = [i for i in range(width) if i != first]
        for child in product(rest, repeat=2):
            path = []
            for word in range(1 << width):
                side = (word >> first) & 1
                path.append(2 * side + ((word >> child[side]) & 1))
            for miss in range(4):
                yield ({first, *child}, child[0] != child[1], tuple(p ^ miss ^ 3 for p in path))


def two_bits():
    """Directly enumerate joint transcripts with arbitrary slow answers.

    There are six possible ranks per query. The first three ranks correspond to
    the three fast tags, the other three have only a slow tag. A slow answer
    can read an arbitrary suffix, even for a rank with its own fast tag.
    """
    seen = Counter()
    for width in (3, 4):
        for left, right in product(trees(width), repeat=2):
            a, adaptive, x = left
            b, branch, y = right
            shared = bool(a & b)
            tags = set(zip(x, y, strict=True))
            require(shared == (len(tags) != 16), "address collision without missing tag")
            seen["pairs"] += 1
            seen["adaptive"] += adaptive or branch
            seen["overlap"] += shared
            # One fast answer required, plus a separate all-fast control.
            direct = {(i, j) for i, j in tags if i != 3 and j != 3}
            region = direct | {(i, v) for i, j in tags if i != 3 and j == 3 for v in range(6)}
            region |= {(v, j) for i, j in tags if i == 3 and j != 3 for v in range(6)}
            seen["recover"] += shared and len(region) == 27
            # z=2, L=3, B=4, Z=9. Price every missing canonical pair at its
            # product mass. A compatible missing pair must spend an extra hit.
            penalty = 81 - sum((3 if i == 3 else 2) * (3 if j == 3 else 2) for i, j in tags)
            require(penalty >= 4 * shared, "missing pair mass")
            for t, count in ((1, len(region)), (2, len(direct))):
                require(2 ** (t + 1) * count <= 162 - penalty, "collision inequality")
            if not shared:
                require((len(region), len(direct)) == (27, 9), "disjoint controls")
    return seen


def audit():
    small, pairs = one_bit(), two_bits()
    require(small == dict(classes=488, plans=13092, productive=6148, mixed=2284, shared=816),
            "one-bit enumeration coverage")
    require(pairs == dict(pairs=23040, adaptive=20160, overlap=22656, recover=192),
            "two-bit enumeration coverage")
    print(f"one-bit classes   {dict(small)}")
    print(f"two-bit trees     {dict(pairs)}")
    print(f"ordinary groups   {dual():,} dual checks")


if __name__ == "__main__":
    audit()
