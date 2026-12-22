"""Discover a vector of nonnegative monomial values by asking for complete entries."""
from collections import Counter, defaultdict
from dataclasses import dataclass
from itertools import combinations

from .factor_span import Quotient, require
from .product_space import Matrix


def contains_zero(support, known):
    if len(known) > 1 << len(support):
        return any(frozenset(t) in known for r in range(1, len(support) + 1) for t in combinations(support, r))
    return any(part <= support for part in known)


def minimal(groups):
    found = set()
    for members in sorted(groups, key=len):
        if not contains_zero(members, found):
            found.add(members)
            yield members


@dataclass(frozen=True)
class Certificate:
    positive: tuple
    zeros: tuple

    @property
    def size(self):
        return len(self.positive) + len(self.zeros)

    def cost(self, prices):
        return sum(prices[k] for k in self.positive + self.zeros)


def recover(catalog, answers):
    """Reconstruct the entire vector from just the selected labels and lengths."""
    known = {}
    for name, size in answers.items():
        require(known.setdefault(catalog[name], size) == size, "inconsistent duplicate product")
    reduced = Quotient(catalog.values(), known)
    derived = {}
    for name, term in catalog.items():
        if term in reduced.zero:
            derived[name] = 0
            continue
        free, weight = reduced.lookup[term]
        require(not free and weight.denominator == 1, "unresolved or non-integral product")
        derived[name] = weight.numerator
    return derived


def cheapest(catalog, values, prices):
    """Post hoc minimum certificate in the nonnegative-real relaxation."""
    active = set()
    positive = []
    vectors = Matrix()
    for key in sorted(catalog, key=lambda k: (prices[k], k)):
        require(type(prices[key]) is int and prices[key] >= 0, "invalid probe price")
        require(type(values[key]) is int and values[key] >= 0, "invalid probe response")
        if values[key]:
            active.update(catalog[key])
            if vectors.insert(Counter(catalog[key])):
                positive.append(key)
    alternatives = defaultdict(list)
    for name, term in catalog.items():
        if not values[name]:
            remaining = frozenset(term) - active
            require(remaining, "zero over positive factors")
            alternatives[remaining].append(name)
    zeros = sorted(min(alternatives[g], key=lambda k: (prices[k], k)) for g in minimal(alternatives))
    return Certificate(tuple(positive), tuple(zeros))


class State:
    """The next probe sees row shapes and past responses. It has no access to future values."""

    def __init__(self, catalog):
        self.rows = {k: Counter(catalog[k]) for k in sorted(catalog)}
        self.support = {k: frozenset(t) for k, t in self.rows.items()}
        self.pending = list(self.rows)
        self.active = set()
        self.positive = Matrix()
        self.zeros = []

    def observe(self, key, value):
        require(type(value) is int and value >= 0 and key in self.pending, "invalid observation")
        self.pending.remove(key)
        if value:
            self.active.update(self.support[key])
            self.positive.insert(self.rows[key])
        else:
            self.zeros.append(self.support[key])

    def choices(self, *, priority=None, order=False):
        blocked = {s - self.active for s in self.zeros}
        require(frozenset() not in blocked, "impossible zero")
        possible = defaultdict(list)
        remaining = []
        for key in self.pending:
            residual = self.support[key] - self.active
            if residual:
                if contains_zero(residual, blocked):
                    continue
            elif not self.positive.residual(self.rows[key]):
                continue
            remaining.append(key)
            possible[residual].append(key)
        self.pending = remaining
        if not remaining or order:
            return remaining[:1]
        if possible.get(frozenset()):
            return possible[frozenset()][:1]
        if priority is None:
            # One representative per class. Stable across differing dictionary orders.
            return sorted(possible[s][0] for s in minimal(possible))
        return [min((k for s in minimal(possible) for k in possible[s]),
                    key=lambda k: (priority[self.support[k]], k))]


def run(catalog, read, *, priority=None, generator=None, order=False, initial=None):
    player = State(catalog)
    for name, value in (initial or {}).items():
        player.observe(name, value)
    answers = {}
    while options := player.choices(priority=priority, order=order):
        key = generator.choice(options) if generator and len(options) > 1 else options[0]
        answers[key] = read(key)
        player.observe(key, answers[key])
    return answers
