"""Project flat OPTIONAL chains to subject-local probes and recover missing-parent masses."""

from dataclasses import dataclass
from math import prod

from ..cardinality import plan
from factor_scope import parse, require, variables


def cases(checkout):
    for c in plan.selected(checkout).values():
        if c.category == "opts":
            yield c, recognize(c.query)


def variable(term):
    return term.startswith(b"?")


def select(required, arms):
    body = b" . ".join(b" ".join(a) for a in required)
    for arm in arms:
        body += b" OPTIONAL { " + b" ".join(arm) + b" }"
    return b"SELECT * WHERE { " + body + b" }"


@dataclass(frozen=True)
class Source:
    """One center, zero or more independent leaves, and at least one dependent chain."""

    mandatory: tuple
    private: tuple
    chains: tuple

    def probes(self):
        for mask in range(1 << len(self.chains)):
            required = list(self.mandatory)
            optional = list(self.private)
            for i, (first, _) in enumerate(self.chains):
                (required if mask & (1 << i) else optional).append(first)
            yield select(required, optional)

    def totals(self):
        for _, suffix in self.chains:
            yield tuple(select([(b"?x1", predicate, b"?x2")], []) for predicate in suffix)


def recognize(text):
    """Only the direct root edge must start at the common subject.

    Each continuation consumes the last fresh variable of exactly
    one chain. Reject forks, cross-chain joins and nested groups.
    """
    mandatory, arms = parse(text)
    if not mandatory:
        return None
    root = mandatory[0][0]
    if not variable(root):
        return None
    sure = {root}
    for s, p, o in mandatory:
        if s != root or variable(p) or o in sure:
            return None
        if variable(o):
            sure.add(o)
    seen = set(sure)
    tail = {}
    edges = []
    for atoms, nested in arms:
        if len(atoms) != 1 or nested:
            return None
        (s, p, o), = atoms
        if variable(p) or s == o:
            return None
        if set(variables(atoms[0])) <= sure:
            # With every endpoint bound, this singleton OPTIONAL keeps
            # its left mapping exactly once on a match or on a miss.
            continue
        if not variable(s) or not variable(o) or len({s, o} & seen) != 1:
            return None
        parent, child = (s, o) if s in seen else (o, s)
        if parent == root and parent == s:
            tail[child] = len(edges)
            edges.append((atoms[0], []))
        elif parent in tail:
            index = tail.pop(parent)
            tail[child] = index
            edges[index][1].append(p)
        else:
            return None
        seen.add(child)
    private = tuple(atom for atom, rest in edges if not rest)
    chains = tuple((atom, tuple(rest)) for atom, rest in edges if rest)
    if not 1 <= len(chains) <= 3 or any(len(suffix) > 2 for _, suffix in chains):
        return None
    return Source(tuple(mandatory), private, chains)


def counts(values):
    require(all(type(n) is int and n >= 0 for n in values))


def masses(values):
    """Invert the superset sums. Every intermediate is a sum of nonnegative masses."""
    counts(values)
    cells = list(values)
    n = len(cells)
    require(n >= 2 and n & (n - 1) == 0)
    stride = 1
    while stride < n:
        for mask in range(n):
            if not mask & stride:
                cells[mask] -= cells[mask | stride]
                require(cells[mask] >= 0)
        stride *= 2
    for required, value in enumerate(values):
        require(value == sum(v for mask, v in enumerate(cells) if required & mask == required))
    return cells


def interval(values, tails):
    """Independent lower and upper cardinality bounds from subject-local counts only."""
    require(1 <= len(tails) <= 3 and len(values) == 1 << len(tails))
    cells = masses(values)
    wildcard, ceilings = [], []
    for totals in tails:
        require(1 <= len(totals) <= 2)
        counts(totals)
        wildcard.append(next((n for n in totals if n), 1))
        ceilings.append(prod(max(1, n) for n in totals))
    lower = 0
    for mask, value in enumerate(cells):
        # A missing first edge leaves the next parent unbound. An
        # entirely empty global continuation also leaves its child
        # unbound for the third step, even after an active first edge.
        lower += value * prod(n for i, n in enumerate(wildcard)
                              if not mask & (1 << i) or tails[i][0] == 0)
    upper = values[0] * prod(ceilings)
    require(values[0] <= lower <= upper)
    return dict(lower=lower, upper=upper, baseline=values[0], all_present=cells[-1], cells=cells)
