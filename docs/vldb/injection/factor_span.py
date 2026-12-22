"""Exact reduction of observed positive products and excluded zero supports."""
from collections import Counter
from fractions import Fraction
from math import gcd, lcm


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def add(target, vector, scale):
    for coordinate, value in vector.items():
        amount = target.get(coordinate, 0) + value * scale
        if amount:
            target[coordinate] = amount
        else:
            target.pop(coordinate, None)


def scaled(vector, factor):
    return {i: factor * value for i, value in vector.items() if value}


class Span:
    """Return both a canonical remainder and its representation in the original rows."""

    def __init__(self, inputs):
        self.rows, self.inputs = {}, inputs
        self.dependencies = []
        for name, values in inputs.items():
            residual, used = self.reduce(values)
            weight = {name: 1}
            add(weight, used, -1)
            if not residual:
                self.dependencies.append(weight)
                continue
            pivot = min(residual)
            normal = Fraction(1, residual[pivot])
            self.rows[pivot] = scaled(residual, normal), scaled(weight, normal)

    def reduce(self, vector):
        residual = scaled(vector, 1)
        used = {}
        # Process only pivots present, in increasing order. A transition
        # can introduce larger coordinates but never an eliminated pivot.
        while True:
            pivot = min((i for i in residual if i in self.rows), default=None)
            if pivot is None:
                proof = dict(residual)
                for source, amount in used.items():
                    add(proof, self.inputs[source], amount)
                require(proof == scaled(vector, 1), "incorrect row reduction")
                return residual, used
            values, original = self.rows[pivot]
            amount = residual[pivot]
            add(residual, values, -amount)
            add(used, original, amount)


def root(n, degree):
    require(type(n) is int and n > 0 and type(degree) is int and degree > 0, "invalid power")
    if degree == 1 or n == 1:
        return n
    left, right = 1, 1 << ((n.bit_length() + degree - 1) // degree)
    while left < right:
        mid = (left + right) // 2
        if mid ** degree < n:
            left = mid + 1
        else:
            right = mid
    require(left ** degree == n, "non-integral root")
    return left


def ratio(terms, sizes):
    """When an integer assignment exists every ratio on the forced-positive support is rational."""
    degree = lcm(*(v.denominator for v in terms.values()))
    numerator = denominator = 1
    for item, amount in terms.items():
        base = sizes[item]
        require(type(base) is int and base > 0, "nonpositive product in denominator or numerator")
        power = amount.numerator * (degree // amount.denominator)
        if power < 0:
            denominator *= base ** (-power)
        else:
            numerator *= base ** power
    common = gcd(numerator, denominator)
    return Fraction(root(numerator // common, degree), root(denominator // common, degree))


class Quotient:
    """Represent each nonzero product by one observed ratio and one free exponential."""

    def __init__(self, terms, known, positive=()):
        require(all(type(n) is int and n >= 0 for n in known.values()), "invalid cardinality")
        active = set(positive).union(*(key for key in known if known[key]))
        forbidden = {frozenset(k) - active for k in known if not known[k]}
        require(frozenset() not in forbidden, "inconsistent zero support")
        rows = {key: Counter(key) for key in sorted(known) if known[key]}
        products = Span(rows)
        for dependency in products.dependencies:
            require(ratio(dependency, known) == 1, "contradictory positive products")
        representatives = {}
        self.zero = set()
        self.lookup = {}
        self.rank = len(products.rows)
        self.active = active
        for term in sorted(set(terms) | {()}):
            names = set(term)
            if any(group <= names for group in forbidden):
                self.zero.add(term)
                continue
            remainder, weights = products.reduce(Counter(term))
            key = tuple(sorted(remainder.items()))
            anchor, reference = representatives.setdefault(key, (term, weights.copy()))
            add(weights, reference, -1)
            amount = ratio(weights, known)
            self.lookup[term] = anchor, amount

    def form(self, polynomial):
        result = {}
        for term, coefficient in polynomial.items():
            if term not in self.zero:
                basis, weight = self.lookup[term]
                add(result, {basis: weight}, coefficient)
        return result
