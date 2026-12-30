"""Brute-force observations. No cut, switch or planner code is imported."""
from collections import Counter, defaultdict
from functools import cache
from itertools import combinations, product
from math import factorial, prod


def require(ok, *context):
    if not ok:
        raise AssertionError(context)


def orbit(vector):
    return factorial(len(vector)) // prod(factorial(n) for n in Counter(vector).values())


def classes(m, n):
    """Keep every labeled completion whose margins are already sorted."""
    by_margin = defaultdict(list)
    for matrix in product(range(1 << n), repeat=m):
        rows = tuple(v.bit_count() for v in matrix)
        if rows != tuple(sorted(rows, reverse=True)):
            continue
        cols = tuple(sum((v >> j) & 1 for v in matrix) for j in range(n))
        if cols == tuple(sorted(cols, reverse=True)):
            by_margin[rows, cols].append(matrix)
    count = sum(orbit(r) * orbit(c) * len(mats) for (r,c), mats in by_margin.items())
    require(count == 1 << (m*n), "permutation coverage", m, n, count)
    return by_margin


def fillings(rows, cols):
    """Fixed margins for selected larger cases. Fill one complete row at a time."""
    def visit(i, owed, prefix):
        if i == len(rows):
            if not any(owed):
                yield prefix
            return
        allowed = [j for j, n in enumerate(owed) if n]
        for positions in combinations(allowed, rows[i]):
            row = sum(1 << j for j in positions)
            new = tuple(v-((row >> j) & 1) for j, v in enumerate(owed))
            if max(new, default=0) <= len(rows)-i-1:
                yield from visit(i+1, new, prefix+(row,))
    return tuple(visit(0, cols, ()))


@cache
def ties(n):
    """Canonical set partitions by order of first occurrence."""
    if n == 0:
        return ((),)
    return tuple(t+(k,) for t in ties(n-1) for k in range(max(t,default=-1)+2))


def partition(values):
    names = {}
    return tuple(names.setdefault(x, len(names)) for x in values)


def rectangle(a, b, width):
    """Is the actual class-count difference a nonzero rectangular contrast?"""
    diff = [(p//width, p%width, x-y) for p,(x,y) in enumerate(zip(a,b,strict=True)) if x!=y]
    if len(diff) != 4:
        return False
    (i,j,z),(ii,k,u),(l,jj,v),(ll,kk,w) = diff
    return i==ii and l==ll and j==jj and k==kk and i!=l and j!=k and z==w==-u==-v


class Projections:
    def __init__(self, rows, cols, matrices):
        m,n = len(rows),len(cols)
        require(matrices and len(set(matrices)) == len(matrices), "matrix roster")
        self.edges = tuple(
            tuple((i,j) for i,r in enumerate(matrix) for j in range(n) if r >> j & 1)
            for matrix in matrices
        )
        for edges in self.edges:
            cr = Counter(i for i,j in edges)
            cc = Counter(j for i,j in edges)
            require(tuple(map(cr.__getitem__, range(m))) == rows and
                    tuple(map(cc.__getitem__, range(n))) == cols, "wrong margins")

        # Each bit p represents the complete probe mask p. Explicitly project
        # *all* completions; no property of alternating paths is assumed here.
        masks = 1 << (m+n)
        self.universe = (1 << masks) - 1
        same = defaultdict(int)
        self.buckets = 0
        self.nonsingleton = 0
        self.ambiguous = 0
        for p in range(masks):
            groups = defaultdict(list)
            for index, matrix in enumerate(matrices):
                observed = tuple(r if p >> i & 1 else r & (p >> m)
                                 for i, r in enumerate(matrix))
                groups[observed].append(index)
            self.buckets += len(groups)
            if len(groups) < len(matrices):
                self.ambiguous += 1
            for indices in groups.values():
                if len(indices) > 1:
                    self.nonsingleton += 1
                    for pair in combinations(indices,2):
                        same[pair] |= 1 << p
        self.links = tuple((i,j,bits) for (i,j), bits in
                           sorted(same.items(), key=lambda x:-x[1].bit_count()))

    def answers(self, a, b):
        return tuple(sum(a[i]*b[j] for i,j in edges) for edges in self.edges)

    def safe(self, answers):
        # A mask fails iff one of its actual response buckets has two answers.
        conflicts = 0
        for i,j,masks in self.links:
            if answers[i] != answers[j]:
                conflicts |= masks
        return self.universe ^ conflicts

    def universal(self, a, b):
        """Exact mask truth for *every* distinct assignment of class values."""
        if not self.links:
            return self.universe
        height,width = max(a,default=-1)+1, max(b,default=-1)+1
        signatures = []
        for edges in self.edges:
            groups = [0]*(height*width)
            for i,j in edges:
                groups[a[i]*width+b[j]] += 1
            signatures.append(tuple(groups))
        maybe = certain = 0
        for i,j,masks in self.links:
            if masks & ~certain and signatures[i] != signatures[j]:
                maybe |= masks
                if rectangle(signatures[i], signatures[j], width):
                    certain |= masks
        # Equal signatures suffice. A four-corner difference is a sufficient
        # inequality witness only. Any gap is an unresolved case, never a guess.
        require(maybe == certain, "unresolved class contrast", a, b, maybe ^ certain)
        return self.universe ^ certain
