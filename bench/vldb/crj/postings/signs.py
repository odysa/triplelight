"""Exhaustive small certificates for stronger negative transfer and simultaneous cover."""
from dataclasses import dataclass
from functools import lru_cache
from itertools import product
from math import prod

from ..oracle.graph import Cursor, LimitExceeded, offline

MODELS = ("chronology", "component", "one_way", "simultaneous", "coupled", "combined")
PRICES = ((1, 0), (0, 1), (1, 1), (4, 1))


@dataclass(frozen=True)
class Prefix:
    paid: int
    arrived: frozenset
    first: tuple
    complete: bool
    exhausted: bool


def _prefixes(role, root, adjacency, width, cells):
    cursor = Cursor(root, adjacency)
    paid, previous, first, closed = 0, None, [], False
    while True:
        yield Prefix(paid, frozenset(cursor.arrived), tuple(first[:width]),
                     closed and 0 < len(first) <= width, cursor.done)
        if cursor.done:
            return
        if cursor.length >= 1024 or len(cells) >= 4096:
            raise LimitExceeded("small_profile")
        head = cursor.pending[0]
        key = (role, head, previous)
        paid |= 1 << cells.setdefault(key, len(cells))
        previous = cursor.step()
        if head == root:
            if previous is None:
                closed = True
            elif previous != root:
                first.append(previous)


def _rule(s, t, f, r, free, index):
    proof = free
    if proof is None:
        if s in r.arrived or t in f.arrived or not f.arrived.isdisjoint(r.arrived):
            proof = True
        elif f.exhausted or r.exhausted:
            proof = False
    links, covers = 0, []
    for xs, ys, complete in ((f.first, (t,), f.complete), ((s,), r.first, r.complete),
                             (f.first, r.first, f.complete and r.complete)):
        required = 0
        for x, y in product(xs, ys):
            premise = index.get((x, y), 0) if x != y else 0
            if not premise:
                complete = False
            required |= premise
        links |= required
        if complete and required:
            covers.append(required)
    # The two-sided rule assumes the direct edge and common middle
    # vertex have been checked first. A direct true answer takes priority.
    return proof, links, () if proof is True else tuple(covers)


def _unsupported(active, no, covers):
    """A valid negative group needs an actual cover at every member."""
    return sum(bit for bit, choices in covers if bit & active
               and not any(mask & ~(no | active) == 0 for mask in choices))


@lru_cache(maxsize=32768)
def evaluate(rules):
    """Compute least proof closures from observed rules, with no graph truth input."""
    bits = [1 << i for i in range(len(rules))]
    all_rows = sum(bits)
    positive = sum(bit for bit, (v, _, _) in zip(bits, rules) if v is True)
    negative = sum(bit for bit, (v, _, _) in zip(bits, rules) if v is False)
    covers = [(bit, choices) for bit, (_, _, choices) in zip(bits, rules)]
    reach = {bit: bit | links for bit, (_, links, _) in zip(bits, rules)}
    for via in bits:
        for source in bits:
            if reach[source] & via:
                reach[source] |= reach[via]
    yes = sum(bit for bit in bits if reach[bit] & positive)
    component = {i: sum(j for j in bits if reach[i] & j and reach[j] & i) for i in bits}
    outcomes = []
    for mode in MODELS:
        no = negative
        while True:
            previous = no
            if mode in ("one_way", "combined", "component", "coupled"):
                neighbors = component if mode in ("component", "coupled") else reach
                for bit in bits:
                    if bit & previous:
                        no |= neighbors[bit]
            if mode in ("simultaneous", "coupled", "combined"):
                # Greatest subset with strict length descent. Transfers
                # from the tentative group cannot help justify the group.
                active = all_rows & ~(yes | no)
                while drop := _unsupported(active, no, covers):
                    active &= ~drop
                no |= active
            else:
                for bit, choices in covers:
                    if any(mask & ~no == 0 for mask in choices):
                        no |= bit
            if no == previous:
                break
        if no & yes:
            raise ArithmeticError("opposite signs inferred")
        outcomes.append(no)
    return yes, tuple(outcomes)


class Problem:
    """Enumerate role prefixes, preserving all posting identities across roots."""
    def __init__(self, graph, demands, plus, inverse, width):
        self.rows = list(dict.fromkeys(demands))
        if len(self.rows) > 16 or type(width) is not int or not 1 <= width <= 16:
            raise ValueError("expected a tiny sign instance")
        self.index = {pair: 1 << i for i, pair in enumerate(self.rows)}
        self.free = {p: graph.free(*p, plus) for p in self.rows}
        truth = offline(graph, self.rows, plus, inverse, max_events=4096).decisions
        self.yes = sum(bit for pair, bit in self.index.items() if truth[pair])
        self.facts = sum(bit for pair, bit in self.index.items() if self.free[pair] is not None)
        self.all = sum(self.index.values())
        self.profiles = {}
        self._cache = {}
        self.roots = 1
        cells = {}
        for role, adj, ids in zip("fr", graph.orient(inverse), zip(*self.rows)):
            roots = dict.fromkeys(ids)
            self.roots = max(self.roots, len(roots))
            for root in roots:
                self.profiles[role, root] = tuple(_prefixes(role, root, adj, width, cells))
                if sum(len(v) for v in self.profiles.values()) > 4096:
                    raise LimitExceeded("sign_positions")

    def _rules(self, lengths):
        for s, t in self.rows:
            i, j = lengths["f", s], lengths["r", t]
            key = s, t, i, j
            if key not in self._cache:
                if len(self._cache) >= 65536:
                    raise LimitExceeded("sign_rules")
                f = self.profiles["f", s][i]
                r = self.profiles["r", t][j]
                self._cache[key] = _rule(s, t, f, r, self.free[s, t], self.index)
            yield self._cache[key]

    def inspect(self, lengths):
        if (set(lengths) != set(self.profiles)
                or any(type(k) is not int or not 0 <= k < len(self.profiles[key]) for key, k in lengths.items())):
            raise ValueError("invalid prefix lengths")
        paid = 0
        for key, k in lengths.items():
            paid |= self.profiles[key][k].paid
        yes, negatives = evaluate(tuple(self._rules(lengths)))
        if yes & ~self.yes or negatives[-1] & self.yes:
            raise ArithmeticError("false inference")
        first, component, one_way, joint, coupled, combined = negatives
        if (first & ~(component & joint) or component & ~one_way
                or (component | joint) & ~coupled or (coupled | one_way) & ~combined):
            raise ArithmeticError("a stronger proof system lost a certificate")
        for (s, t), bit in self.index.items():
            if combined & bit and not self.facts & bit:
                f = self.profiles["f", s][-1].paid
                r = self.profiles["r", t][-1].paid
                if f & ~paid and r & ~paid:
                    raise ArithmeticError("neither orientation has a paid exhaustion")
        done = {name for name, no in zip(MODELS, negatives) if yes | no == self.all}
        return paid.bit_count(), sum(lengths.values()), done

    def optimize(self, *, limit=2_000_000):
        sizes = [len(v) for v in self.profiles.values()]
        count = prod(sizes)
        if count > limit:
            raise LimitExceeded("sign_vectors")
        best = {m: [float("inf")]*len(PRICES) for m in MODELS}
        for vector in product(*(range(n) for n in sizes)):
            u, e, done = self.inspect(dict(zip(self.profiles, vector)))
            for m in done:
                for i, (a, b) in enumerate(PRICES):
                    best[m][i] = min(best[m][i], a*u+b*e)
        original = best["chronology"]
        if any(costs[0] != original[0] for costs in best.values()):
            raise ArithmeticError("more powerful negatives changed the pure posting optimum")
        for i, (a, b) in enumerate(PRICES):
            for costs in best.values():
                if (type(costs[i]) is not int or costs[i] > original[i]
                        or original[i]*(a+b) > costs[i]*(a+b*self.roots)):
                    raise ArithmeticError("mixed-price conversion failed")
        return best, count
