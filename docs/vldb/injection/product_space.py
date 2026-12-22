"""Exact product supports, dependence tests and bounded-width probe priorities."""
from fractions import Fraction
from math import comb

from .factor_span import add, require, scaled


class Matrix:
    """Echelon basis with positive and negative rational coefficients."""

    def __init__(self):
        self.rows = {}

    def residual(self, values):
        row = scaled(values, 1)
        while True:
            pivot = min((i for i in row if i in self.rows), default=None)
            if pivot is None:
                return row
            add(row, self.rows[pivot], -row[pivot])

    def insert(self, values):
        residual = self.residual(values)
        if not residual:
            return False
        pivot = min(residual)
        self.rows[pivot] = scaled(residual, Fraction(1, residual[pivot]))
        return True


def point(support, width, names):
    """Coefficients of a monic polynomial with the support's labels as its nonzero roots."""
    p = [1]
    for symbol in sorted(support):
        code = names[symbol]
        p.append(0)
        for j in range(len(p) - 1, 0, -1):
            p[j] -= code * p[j - 1]
    return tuple(p[1:] + [0] * (width - len(support)))


def priorities(supports):
    """Minimum separating degree plus one. Work only with functions on this finite catalog."""
    scope = sorted(set(supports), key=lambda s: (len(s), sorted(s)))
    require(scope and all(scope), "each product must have positive width")
    width = max(map(len, scope))
    names = {v: i + 1 for i, v in enumerate(sorted(set().union(*scope)))}
    points = [point(s, width, names) for s in scope]
    inside = [[j for j, t in enumerate(scope) if t < s] for s in scope]
    basis = Matrix()
    newest = [dict.fromkeys(range(len(scope)), 1)]
    basis.insert(newest[0])
    priority = {}
    for level in range(1, len(scope) + 1):
        residual = [basis.residual({i: 1}) for i in range(len(scope))]
        for i, support in enumerate(scope):
            if support in priority:
                continue
            free = Matrix()
            for j in inside[i]:
                free.insert(residual[j])
            if not free.residual(residual[i]):
                priority[support] = level
        require(len(priority) <= comb(width + level - 1, width), "inconsistent separator bound")
        if len(priority) == len(scope):
            return priority
        fresh = []
        for feature in newest:
            for column in range(width):
                multiplied = {i: value * points[i][column] for i, value in feature.items() if points[i][column]}
                if basis.insert(multiplied):
                    fresh.append(multiplied)
        require(fresh, "distinct supports were not separated")
        newest = fresh
    raise ValueError("dimension exceeded the support count")


def schedule(supports):
    """A disjoint packing can already certify the same counting bound for every answer."""
    scope = sorted(set(supports), key=lambda s: (len(s), sorted(s)))
    require(scope and all(scope), "empty support set")
    width = max(map(len, scope))
    occupied = set()
    lower = 0
    for row in scope:
        if occupied.isdisjoint(row):
            occupied.update(row)
            lower += 1
    if len(scope) <= comb(width + lower - 1, width):
        return dict.fromkeys(scope, 1), lower, False
    return priorities(scope), lower, True


def groups(catalog):
    """Disjoint variable sets allow independent reconstruction."""
    parent = {}

    def find(symbol):
        parent.setdefault(symbol, symbol)
        while symbol != parent[symbol]:
            parent[symbol] = parent[parent[symbol]]
            symbol = parent[symbol]
        return symbol

    for exponents in catalog.values():
        require(exponents and tuple(sorted(exponents)) == exponents, "noncanonical or empty exponent")
        for v in exponents[1:]:
            parent[find(v)] = find(exponents[0])
    result = {}
    for key in sorted(catalog):
        factor = find(catalog[key][0])
        result.setdefault(factor, {})[key] = catalog[key]
    return tuple(result.values())
