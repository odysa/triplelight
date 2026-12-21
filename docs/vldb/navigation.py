"""Finite checks for the directory and reverse-access bounds in navigation.md."""

from itertools import combinations, product
from math import comb, prod

from . import (
    directory_four_check,
    directory_joint,
    directory_ledger,
    directory_modal_check,
    directory_rate,
    directory_shifts_check,
)


def require(ok, message):
    if not ok:
        raise ArithmeticError(message)


def directory_only():
    """All public fast subsets, all assignments, and all graph completions."""
    # Four subjects. Each reverse list has one of C_j sorted answers.
    choices = [list(combinations(range(4), k)) for k in (1, 2, 3)]
    weights = (1, 3, 2)
    graphs = list(product(*choices))
    largest = 0
    for flags in product((0, 1), repeat=len(choices)):
        fixed = [j for j, on in enumerate(flags) if on]
        if sum(weights[j] for j in fixed) < 4:
            continue
        states = {}
        for x in graphs:
            key = tuple(x[j] for j in fixed)
            states[key] = states.get(key, 0) + 1
        expected = prod(len(choices[j]) for j in fixed)
        require(len(states) == expected, "directory enumeration")
        require(set(states.values()) == {len(graphs) // expected}, "completion count")
        largest = max(largest, max(states.values()))
    require((len(graphs), largest) == (96, 4), "zero-probe bound")
    print(f"directory only    {len(graphs)} graphs, at most {largest} per state, 24 states")


def regions(c, m, b, t):
    """Enumerate maximal per-coordinate supports, allowing arbitrary adaptive reads.

    A forced coordinate rejects a graph outside its support. A flexible one
    merely loses a fast answer. Smaller supports extend to these maximal sizes.
    """
    symbols = range(c)
    words = list(product(symbols, repeat=m))
    all_graphs = (1 << len(words)) - 1
    masks = []
    for j in range(m):
        column = []
        for forced in (False, True):
            for support in combinations(symbols, (1 << b) - 1 + forced):
                match = sum(1 << i for i, x in enumerate(words) if x[j] in support)
                column.append((forced, match))
        masks.append(column)
    regions = set()
    profiles = 0
    for rule in product(*masks):
        profiles += 1
        allowed = all_graphs
        at_least = [all_graphs] + [0] * t
        for forced, match in rule:
            if forced:
                allowed &= match
            for n in reversed(range(1, t + 1)):
                at_least[n] |= match & at_least[n - 1]
        regions.add(allowed & at_least[t])
    return profiles, regions, all_graphs


def tiny_adaptive():
    profiles, masks, all_graphs = regions(c=3, m=4, b=1, t=2)
    # Even allowing all arbitrary answers on slow reads, any two states miss a graph.
    require(all(x | y != all_graphs for x in masks for y in masks), "two-state cover")
    words = list(product(range(3), repeat=4))
    modes = [sum(1 << i for i, x in enumerate(words) if x.count(a) >= 2)
             for a in range(3)]
    require(set(modes) <= masks and modes[0] | modes[1] | modes[2] == all_graphs, "modal cover")
    print(f"adaptive          {profiles} profiles, {len(masks)} regions, 3 states necessary and sufficient")


def histograms(c, m):
    if c == 1:
        yield (m,)
    else:
        for n in range(m + 1):
            for rest in histograms(c - 1, m - n):
                yield (n, *rest)


def check_modal(c, m, b):
    """Check the fixed payload on all symbols and cover all words by symmetry."""
    block = (1 << b) - 1
    d = (c + block - 1) // block
    cells = [tuple(1 + x % block if i == x // block else 0 for i in range(d))
             for x in range(c)]
    require(c > (1 << b) and len(set(cells)) == c, "alphabet or payload")
    for x, record in enumerate(cells):
        require(sum(bool(v) for v in record) == 1, "one field per answer")
        for i, v in enumerate(record):
            require(0 <= v <= block and (not v or i * block + v - 1 == x), "decoding")
    mass = 0
    minimum = m
    for counts in histograms(c, m):
        # Permuting columns preserves every bucket count, hence also the maximum.
        hits = [sum(n for n, record in zip(counts, cells, strict=True) if record[i])
                for i in range(d)]
        minimum = min(minimum, max(hits))
        remaining, permutations = m, 1
        for n in counts:
            permutations *= comb(remaining, n)
            remaining -= n
        mass += permutations
    require(mass == c ** m and minimum == (m + d - 1) // d >= d - 1, "coverage")
    print(f"C={c}, m={m}, b={b}    {mass:,} graphs, {d} states, minimum {minimum} fast answers")


if __name__ == "__main__":
    directory_only()
    tiny_adaptive()
    check_modal(3, 12, 1)
    check_modal(8, 8, 2)
    directory_rate.audit()
    directory_joint.audit()
    directory_modal_check.audit()
    directory_four_check.audit()
    directory_shifts_check.audit()
    directory_ledger.audit()
