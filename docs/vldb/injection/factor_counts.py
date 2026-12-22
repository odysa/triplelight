"""Combine exact length equations without eliminating endpoint identities or union tags."""
from fractions import Fraction

from .factor_span import Quotient, Span, require


def natural(n):
    require(n >= 0 and n.denominator == 1, "inconsistent length equations")
    return n.numerator


def scalar(terms, values):
    return sum(c * values[k] for k, c in terms.items())


def put(table, term, count):
    require(type(count) is int and count >= 0 and table.setdefault(term, count) == count,
            "contradictory term size")


def consequences(equations, sizes, products, positives):
    """Any positive residual sum forces its common factors positive."""
    for key, n in sizes.items():
        polynomial = equations[key]
        left = n - sum(products[t] * weight for t, weight in polynomial.items() if t in products)
        pending = polynomial.keys() - products.keys()
        require(left >= 0 and (pending or left == 0), "observed sum inconsistent")
        if left == 0:
            for t in pending:
                put(products, t, 0)
        elif len(pending) == 1:
            t, = pending
            put(products, t, natural(Fraction(left, polynomial[t])))
        else:
            positives.update(set.intersection(*(set(term) for term in pending)))


class Linear:
    def __init__(self, equations, sizes, quotient):
        self.q, self.values = quotient, {None: 1}
        linear = {None: {(): 1}}
        for name, count in sizes.items():
            require(name is not None, "reserved observation label")
            linear[name] = quotient.form(equations[name])
            self.values[name] = count
        self.basis = Span(linear)
        for dependency in self.basis.dependencies:
            require(not scalar(dependency, self.values), "contradictory linear dependency")

    def evaluate(self, row):
        remaining, weights = self.basis.reduce(self.q.form(row))
        return None if remaining else natural(scalar(weights, self.values))


class Equations:
    """One system per evidence pool. No target answer is assumed."""

    def __init__(self, equations, sizes):
        self.equations = equations
        self.sizes = dict(sorted(sizes.items()))
        require(sizes.keys() <= equations.keys(), "observations outside grammar")
        require(all(type(n) is int and n >= 0 for n in sizes.values()), "invalid measured size")
        self.terms = {()}
        for polynomial in equations.values():
            for term, weight in polynomial.items():
                require(tuple(sorted(term)) == term and type(weight) is int and weight > 0, "invalid polynomial")
                self.terms.add(term)
                self.terms.update((v,) for v in term)

    def infer(self, *, sums=True):
        fixed, nonzero, trace = {(): 1}, set(), []
        while True:
            old = len(fixed), len(nonzero)
            if sums:
                consequences(self.equations, self.sizes, fixed, nonzero)
            else:
                for name, count in self.sizes.items():
                    row = self.equations[name]
                    if len(row) == 1:
                        (term, weight), = row.items()
                        put(fixed, term, natural(Fraction(count, weight)))
            q = Quotient(self.terms, fixed, nonzero)
            for term in q.zero:
                put(fixed, term, 0)
            for term, (base, scale) in q.lookup.items():
                if not base:
                    put(fixed, term, natural(scale))
            derived = len(fixed)
            linear = Linear(self.equations, self.sizes if sums else {}, q)
            for term in sorted(self.terms - fixed.keys()):
                amount = linear.evaluate({term: 1})
                if amount is not None:
                    put(fixed, term, amount)
            trace.append(dict(identified=len(fixed), nonzero=len(nonzero), zero=len(q.zero),
                              active=len(q.active), span=q.rank, derived=derived, linear=len(fixed) - derived))
            if old == (len(fixed), len(nonzero)):
                break
        answers = {k: value for k, row in self.equations.items() if (value := linear.evaluate(row)) is not None}
        for k, n in self.sizes.items():
            require((not sums and k not in answers) or answers.get(k) == n, "observation not reproduced")
        return answers, fixed, trace
