"""Finance distinct roles of a live sink while paying each shared posting once."""
from collections import defaultdict
from math import gcd

from .sink import run


def _next(role, cursor):
    # Only the already delivered predecessor is inspected.
    v = cursor.pending[0]
    previous = cursor.adjacency.get(v, ())[cursor.offset-1] if cursor.offset else None
    return role, v, previous


class Ledger:
    def __init__(self, alpha, beta):
        if any(type(n) is not int or n < 0 for n in (alpha, beta)) or not alpha+beta:
            raise ValueError("expected two nonnegative prices with positive sum")
        self.alpha, self.beta = alpha, beta
        self.postings, self.pending, self.read = {}, {}, set()
        self.dual = self.full = self.discount = self.shared = self.free = 0

    def fund(self, roots):
        # A changed pivot can offer the same unadvanced private event again.
        groups = defaultdict(list)
        delta = self.alpha+self.beta
        for key, cursor in roots.items():
            item = _next(key[0], cursor)
            groups[item].append(key)
            owed = self.postings.setdefault(item, self.alpha)
            previous, due = self.pending.setdefault(key, (item, self.beta))
            if previous != item:
                raise ArithmeticError("an unfinished role lost its saved prefix")
            delta = min(delta, owed+due)
        self.dual += delta
        self.full += len(roots)*delta
        self.free += delta == 0
        self.shared += len(groups) != len(roots)
        ready = set()
        for item, members in groups.items():
            first = min(delta, self.postings[item])
            self.postings[item] -= first
            self.discount += first*(len(members)-1)
            for key in members:
                _, due = self.pending[key]
                due -= delta-first
                if due < 0:
                    raise ArithmeticError("overpaid a private delivery")
                if due or self.postings[item]:
                    self.pending[key] = item, due
                else:
                    del self.pending[key]
                    ready.add(key)
                    self.read.add(item)
        return [k for k in roots if k in ready]

    def finish(self, c):
        paid = self.alpha*len(self.read) + self.beta*c.events
        private = sum(self.beta-b for _, b in self.pending.values())
        shared = sum(self.alpha-b for key, b in self.postings.items() if key not in self.read)
        credit = self.full-self.discount
        step = gcd(self.alpha, self.beta)
        if (not self.dual <= paid <= credit <= self.full <= c.max_roots*self.dual
                or credit != paid+private+shared
                or private+shared > len(self.pending)*(self.alpha+self.beta-step)
                or (not self.alpha*self.beta and credit != paid)
                or any(not (self.postings[key]+b) for key, b in self.pending.values()
                       if self.beta)):
            raise ArithmeticError("inconsistent mixed-price certificate")
        return dict(alpha=self.alpha, beta=self.beta, events=c.events, edges=c.edges,
                    rounds=c.rounds, max_roles=c.max_roots, cycles=c.cycle_rounds,
                    items=len(self.read), paid=paid, dual=self.dual, credit=credit,
                    discount=self.discount, same_key=self.shared, free_rounds=self.free,
                    unused_private=private, unread_credit=shared, pending=len(self.pending))


def priced(graph, rows, plus, inverse, width, alpha, beta):
    ledger = Ledger(alpha, beta)
    c, answers = run(graph, rows, plus, inverse, width, finance=ledger.fund)
    return ledger.finish(c), answers
