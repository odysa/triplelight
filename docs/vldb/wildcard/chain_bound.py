"""Check an adversarial lower bound for the two fixed chain traversals."""

import argparse
from collections import Counter, defaultdict
from dataclasses import dataclass
from fractions import Fraction
import json
from pathlib import Path

# Positive integers represent fixed predicate and term IDs in one graph.
REQUIRED, FIRST, TAIL, GUARD, DOMAIN = range(1, 6)


def require(condition):
    if not condition:
        raise ValueError("invalid ordered OPTIONAL traversal or adversary")


@dataclass(frozen=True)
class Family:
    """There are 3j eligible roots and M first edges per positive root."""

    j: int
    m: int

    def __post_init__(self):
        require(type(self.j) is type(self.m) is int and self.j > 0 and self.m >= 2)

    @property
    def n(self):
        return 3 * self.j

    @property
    def a(self):
        return 2 * self.j * self.m

    @property
    def h(self):
        # Mandatory count, tail total, n+1 root seeks and n first degrees.
        return 2 * self.n + 3

    @property
    def owners(self):
        return 2 * self.n * self.m

    def lower(self, buffer):
        require(type(buffer) is int and 0 <= buffer < self.j)
        return 1 + Fraction(self.a - 2 * self.m * buffer, self.h + self.a + 3)

    def graph(self, *, truncate=False, observed=None):
        """Keep total predicate sizes, term IDs and the entire root set fixed."""
        require(not (truncate and observed is not None))
        require(observed is None or type(observed) is int and 0 <= observed < self.a)
        # The last owner absorbs every unexposed degree. If an owner ID
        # was seen without a degree, that very owner can absorb the tail.
        last = self.owners - 1 if observed is None else (observed + 1) // 3
        root = DOMAIN + 1
        child = root + 2 * self.n
        owner = child + self.n * self.m
        leaf = owner + self.owners
        for x in range(self.n):
            yield root + x, REQUIRED, GUARD
            parent = root + x + (self.n if truncate and x >= self.j else 0)
            for k in range(self.m):
                yield parent, FIRST, child + x * self.m + k
        for i in range(2 * self.owners):
            yield owner + min(i // 2, last), TAIL, leaf + i
        # Keep even unused owner and dummy IDs in the dictionary.
        for value in range(root, leaf + 2 * self.owners):
            yield value, DOMAIN, value


@dataclass(frozen=True)
class Cursors:
    metadata: tuple
    forward: tuple
    reverse: tuple
    common: int
    answer: int

    @property
    def f(self):
        return sum(len(steps) for _, _, steps in self.forward)

    @property
    def r(self):
        return len(self.reverse)


def inspect(triples):
    """Produce actual seek and count responses, including empty predecessor reads."""
    graph = list(triples)
    require(len(set(graph)) == len(graph))
    counts = Counter(p for _, p, _ in graph)
    roots = sorted(s for s, p, o in graph if p == REQUIRED and o == GUARD)
    neighbors, parents, tails = defaultdict(list), defaultdict(list), Counter()
    for s, p, o in graph:
        if p == FIRST:
            neighbors[s].append(o)
            parents[o].append(s)
        elif p == TAIL:
            tails[s] += 1
    forward, reverse, answers = [], [], 0
    for x in roots:
        children = sorted(neighbors[x])
        observed = tuple(r for y in children for r in (("child", y), ("incident", tails[y])))
        forward.append((x, len(children), observed))
        answers += (sum(max(1, tails[y]) for y in children) if children else max(1, counts[TAIL]))
    for y, degree in sorted(tails.items()):
        require(degree > 1 and not parents[y])
        reverse.extend([("owner", y), ("degree", degree), ("predecessor", None)])
    ids = sorted({value for t in graph for value in t})
    require(ids == list(range(1, len(ids) + 1)))
    metadata = (len(ids), tuple(sorted(counts.items())), tuple(roots))
    return Cursors(metadata, tuple(forward), tuple(reverse), 2 * len(roots) + 3, answers)


def verify(family):
    """Check every reverse position at the cut and every permitted buffer size."""
    j, m, a, h = family.j, family.m, family.a, family.h
    reference = inspect(family.graph())
    short = inspect(family.graph(truncate=True))
    require(reference.metadata == short.metadata and reference.reverse == short.reverse)
    require(reference.forward[:j] == short.forward[:j])
    require(reference.f == 3 * a and short.f == a and reference.r == 9 * a)
    require(reference.common == short.common == h)
    require(reference.answer == 3 * j * m and short.answer == j * m + 2 * j * 2 * family.owners)
    trials = Counter()
    for r in range(reference.r + 1):
        if r < a:
            alternative = inspect(family.graph(observed=r))
            require(reference.metadata == alternative.metadata and reference.forward == alternative.forward)
            require(reference.reverse[:r] == alternative.reverse[:r])
            require(alternative.common == h and reference.answer == alternative.answer)
            require(r < alternative.r <= r + 4 <= a + 3 <= 3 * a)
            kind = "coalesce"
        else:
            alternative, kind = short, "truncate"
        for b in range(j):
            # Abandoning forward viability before the cut forces the
            # entire long reverse certificate. The reference alone
            # suffices in that case. Otherwise at least j-b jobs have
            # already been settled forward.
            require(Fraction(h + reference.r, h + reference.f) >= family.lower(b))
            progress = a - 2 * m * b
            if r >= a:
                paid = min(reference.r, r + progress)
            else:
                paid = min(alternative.f + r, progress + alternative.r)
            oracle = h + min(alternative.f, alternative.r)
            require(Fraction(h + paid, oracle) >= family.lower(b))
            trials[kind] += 1
    return trials


def certificate():
    trials = Counter()
    cases = []
    for j in range(1, 5):
        for m in range(2, 7):
            counts = verify(Family(j, m))
            trials.update(counts)
            cases.append((j, m, counts))
    growth = []
    for j in (2, 4, 8, 16, 32, 64, 256, 1024):
        family = Family(j, 8 * j)
        value = family.lower(1)
        growth.append(dict(roots=family.n, degree=family.m, buffer=1, shared=family.h,
                           numerator=value.numerator, denominator=value.denominator))
    return dict(families=len(cases), cases=cases, cuts=trials, analytic=growth)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    result = certificate()
    with parser.parse_args().output.open("x") as stream:
        json.dump(result, stream, sort_keys=True, indent=2)
        stream.write("\n")
