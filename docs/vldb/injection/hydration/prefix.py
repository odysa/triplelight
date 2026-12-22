"""Produce pure prefix deductions. Query outcomes and prices are hidden until every hint is fixed."""
from collections import defaultdict

from ..factor_span import Quotient, require
from ..product_timeline import Ledger


class Prefix:
    def __init__(self, forms, prior, registration, plans):
        self.plans = plans
        self.book = Ledger(forms, prior, set(registration["roster"]), registration["controls"])
        self.targets = defaultdict(set)
        self.cache = {}
        for key, seeds in plans.items():
            player = self.book.group[key]
            for s in seeds:
                if s.flat:
                    self.targets[player].add(s.term)

    def _sizes(self, player):
        history = self.book.history[player]
        old, answers = self.cache.get(player, (-1, {}))
        if old == len(history):
            return answers
        observed = {}
        for label, n in history.items():
            term = self.book.products[label]
            require(observed.setdefault(term, n) == n, "changed duplicate")
        reduced = Quotient(self.targets[player], observed)
        answers = {}
        for name, (basis, amount) in reduced.lookup.items():
            if not basis:
                require(amount.denominator == 1, "non-integral component")
                if 0 < amount.numerator < 1 << 63:
                    answers[name] = amount.numerator
        self.cache[player] = (len(history), answers)
        return answers

    def propose(self, key):
        rule, scalar = self.book.decide(key)
        hints = ()
        if rule != "control" and key in self.plans:
            available = self._sizes(self.book.group[key])
            hints = tuple(available.get(s.term) if s.flat else None for s in self.plans[key])
        return rule, scalar, hints

    def accept(self, key, rows):
        self.book.accept(key, rows)
