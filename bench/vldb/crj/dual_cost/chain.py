"""Finite checks of the degree-preserving witness in README.md."""

from collections import defaultdict
from fractions import Fraction
from itertools import count
from math import ceil
from typing import NamedTuple


class Witness(NamedTuple):
    cuts: int
    variants: int
    max_remaining: int


def _tape(adj, start, target=None):
    """Emit logical (posting head, previous neighbor) keys and their returns."""
    pending, seen = [start], {start}
    for head in pending:
        previous = None
        for child in sorted(adj[head]):
            yield (head, previous), child
            if child == target:
                return
            if child not in seen:
                pending.append(child)
                seen.add(child)
            previous = child
        yield (head, previous), None


def _observe(edges, roots, goal):
    forward, opposite = defaultdict(set), defaultdict(set)
    for u, v in edges:
        forward[u].add(v)
        opposite[v].add(u)
    # Missing lists have degree zero on the same public vertex universe.
    summaries = {
        (role, head): (len(row), min(row), max(row))
        for role, index in enumerate((forward, opposite))
        for head, row in index.items()
    }
    selected = tuple(tuple(_tape(forward, x, goal)) for x in roots)
    return summaries, selected, tuple(_tape(opposite, goal))


def _family(m, d, k):
    labels = count()
    low_source, low_sink = next(labels), next(labels)
    heavy, dummy, shared = [[next(labels) for _ in range(k)] for _ in range(3)]
    leaves = [next(labels) for _ in range(d)]
    chain, private = [[next(labels) for _ in range(k)] for _ in range(2)]
    hub = next(labels)
    roots = [next(labels) for _ in range(m)]
    goal, high_sink, high_source = next(labels), next(labels), next(labels)
    fixed = {(x, hub) for x in roots} | {(hub, x) for x in leaves + [chain[-1]]}
    fixed.update(zip(chain, [goal] + chain[:-1], strict=True))
    fixed.update((x, y) for x in shared for y in heavy)
    fixed.update((x, y) for x in (low_source, high_source) for y in chain + private)
    fixed.update((x, y) for x in heavy + dummy for y in (low_sink, high_sink))

    def variant(retained):
        edges = fixed.copy()
        for c, h, u, v in zip(heavy, dummy, chain, private, strict=True):
            edges.update(((c, u), (h, v)) if c in retained else ((h, u), (c, v)))
        return _observe(edges, roots, goal)

    return variant, set(heavy), set(roots), chain[-1], goal


def check_chain(m, d, k, scale):
    """Check all integer reverse cuts below scale times the shared prefix.

    Intended for small instances. The scale is a positive integer or Fraction.
    """
    if any(type(x) is not int or x < 1 for x in (m, d, k)) or k < 3:
        raise ValueError("require integers m >= 1, d >= 1 and k >= 3")
    if type(scale) not in (int, Fraction) or scale <= 0:
        raise ValueError("expected a positive exact scale")
    common, early = 2 * d + 2 * k + 1, 2 * d + 3
    if k * (k - 2) <= (1 + scale) * (common + 2 * m):
        raise ValueError("insufficient chain length for this scale")
    variant, heavy, roots, last, goal = _family(m, d, k)
    public, selected, reverse = variant(heavy)

    # Even the strongest meeting prefix strictly before reaching u_k must
    # leave the d sink ends to F. Check direct witnesses as well.
    first = next((i for i, (_, v) in enumerate(reverse, 1) if v == last), 0)
    if first < k * (k - 2):
        raise AssertionError("reverse reached the chain too early")
    arrived = {v for _, v in reverse[:first - 1] if v is not None}
    if roots & arrived:
        raise AssertionError("early direct reverse answer")
    prefixes = set()
    for word in selected:
        if len(word) != common + 2 or word[-1][1] != goal:
            raise AssertionError("wrong direct prefix")
        if any(v in arrived for _, v in word[:early + 1]):
            raise AssertionError("early meeting")
        prefixes.update(key for key, _ in word[:early + 2])
    if len(prefixes) != early + 2 * m:
        raise AssertionError("wrong distinct lower bound")
    if len({key for word in selected for key, _ in word}) != common + 2 * m:
        raise AssertionError("wrong all-selected price")

    cuts = ceil(scale * common)
    retained = set()
    variants = remaining = 0
    for r in range(cuts):
        if r == 0 or reverse[r - 1][1] in heavy:
            if r:
                retained.add(reverse[r - 1][1])
            summary, words, short = variant(retained)
            variants += 1
            if (summary, words) != (public, selected):
                raise AssertionError("visible metadata or selected prefix changed")
            hits = {v: i for i, (_, v) in enumerate(short, 1) if v in roots}
            if hits.keys() != roots:
                raise AssertionError("opposite prefix missed a demand")
            finish = max(hits.values())
        if short[:r] != reverse[:r]:
            raise AssertionError(f"opposite transcript differs at cut {r}")
        remaining = max(remaining, finish - r)
    if remaining > 8 * k + 5 + m:
        raise AssertionError("excessive remaining work after switch")
    return Witness(cuts, variants, remaining)
