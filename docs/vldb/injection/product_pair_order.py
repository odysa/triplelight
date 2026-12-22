"""Probe monomials with at most two distinct factors by independent variable permutations."""
from collections import Counter
from fractions import Fraction
from math import comb

from .factor_span import require
from .product_probes import State


def indispensable(catalog):
    """Every row is required on every input, for arbitrary positive widths."""
    incident = Counter(x for row in catalog.values() for x in set(row))
    return all(any(incident[x] == 1 for x in row) for row in catalog.values())


def initial(catalog):
    player = State(catalog)
    require(player.support and all(0 < len(s) <= 2 for s in player.support.values()),
            "pair policy needs one or two distinct factors per request")
    return player


def options(player):
    """Free consequences, known-positive rank and single-coordinate requests come first."""
    labels = player.choices()
    return next(([k] for k in labels if len(player.support[k] - player.active) < 2), labels)


def winner(edges, order, *, by_label=False):
    """Pick the first completed pair, preferring the earlier other endpoint unless using labels."""
    at = {v: i for i, v in enumerate(order)}
    if by_label:
        return min(edges, key=lambda k: (max(at[x] for x in edges[k]), k))
    return min(edges, key=lambda k: sorted((at[x] for x in edges[k]), reverse=True))


def run(catalog, read, rng, *, by_label=False):
    player = initial(catalog)
    answers = {}
    edges = None
    draws = 0
    while choices := options(player):
        if len(choices) == 1:
            key = choices[0]
        else:
            if edges is None:
                edges = {k: player.support[k] for k in choices}
                symbols = sorted(set().union(*edges.values()))
            live = set(choices)
            require(live <= edges.keys(), "new pair outside initial graph")
            while True:
                draws += 1
                rng.shuffle(symbols)
                key = winner(edges, symbols, by_label=by_label)
                if key in live:
                    break
        answers[key] = read(key)
        player.observe(key, answers[key])
    return answers, draws


def bound(n, c):
    """Expected purchases under a fixed, oblivious truth assignment."""
    require(1 <= c <= n, "bad certificate size")
    waste = n - c
    room = comb(c + 1, 2) - 1
    return c + Fraction(waste * room, max(1, waste + room))


def complete_mean(vertices, width):
    n = comb(vertices, width)
    return Fraction(n + 1, 2) + Fraction(vertices - width, width + 1)
