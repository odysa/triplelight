"""Execute a trusted plan against a simple relation with known labeled degrees.

Read only selected adjacency lists. The score object may aggregate a whole
rectangle in closed form. Arbitrary scores support exact integer arithmetic.
"""
from itertools import accumulate


class Batch:
    """Represent a vector of independent products without a Cartesian product."""

    def __init__(self, left, right, dimensions):
        self.left = left
        self.right = right
        self.d = dimensions

    def _sum(self, values, ids):
        acc = [0] * self.d
        for i in ids:
            for k in range(self.d):
                acc[k] += values[i][k]
        return acc

    def cell(self, i, j):
        return tuple(x*y for x, y in zip(self.left[i], self.right[j], strict=True))

    def full(self, u, v):
        a, b = self._sum(self.left, u), self._sum(self.right, v)
        return tuple(x*y for x, y in zip(a, b, strict=True))

    def fixed(self, order, lengths):
        # Sweep the forced row prefixes once per batch, longest prefix last.
        acc = [0] * self.d
        running = [0] * self.d
        start = 0
        for j in sorted(range(len(lengths)), key=lengths.__getitem__):
            while start < lengths[j]:
                i = order[start]
                for k, v in enumerate(self.left[i]):
                    running[k] += v
                start += 1
            for k, v in enumerate(self.right[j]):
                acc[k] += v * running[k]
        return acc


class Explicit:
    """Vector-valued matrix. A forced full rectangle can require a dense sum."""

    def __init__(self, scores, dimensions):
        self.scores = scores
        self.d = dimensions

    def cell(self, i, j):
        return self.scores[i][j]

    def full(self, u, v):
        acc = [0] * self.d
        for i in u:
            for j in v:
                for k, value in enumerate(self.cell(i, j)):
                    acc[k] += value
        return tuple(acc)

    def fixed(self, order, lengths):
        acc = [0] * self.d
        for j, n in enumerate(lengths):
            for i in order[:n]:
                for k, value in enumerate(self.cell(i, j)):
                    acc[k] += value
        return acc


def _unit(degrees):
    nonzero = [i for i, value in degrees.items() if value]
    if not nonzero:
        return None
    if len(nonzero) != 1 or degrees[nonzero[0]] != 1:
        raise ValueError("expected at most one exceptional cell")
    return nonzero[0]


def _finish(piece, r, c, w, add):
    if not r or not c:
        return
    if piece.mode == "add":
        a, b = next(iter(r)), next(iter(c))
        for i, d in r.items():
            add(w.cell(i, b), d)
        for j, d in c.items():
            add(w.cell(a, j), d)
        add(w.cell(a, b), -sum(r.values()))
        return
    high = piece.mode == "high"
    if high:
        add(w.full(r, c))
        r = {i: len(c)-d for i, d in r.items()}
        c = {j: len(r)-d for j, d in c.items()}
    i, j = _unit(r), _unit(c)
    if (i is None) != (j is None):
        raise ValueError("mismatched exceptional axes")
    if i is not None:
        add(w.cell(i, j), -1 if high else 1)


def execute(plan, rows, cols, scores, read):
    """Return an exact vector. read("R",i) and read("C",j) cost one list each.

    The plan, margins, weights and reader must describe the same relation.
    No inference is made about entries outside the simple default graph.
    """
    order = sorted(range(len(rows)), key=lambda i: -rows[i])
    rank = {i: k for k, i in enumerate(order)}
    fixed = list(cols)
    for p in plan.parts:
        for j in p.C:
            fixed[j] = rank[p.R[0]]
    change = [0] * (len(rows)+1)
    for n in fixed:
        change[0] += 1
        change[n] -= 1
    forced = dict(zip(order, accumulate(change[:-1]), strict=True))
    total = list(scores.fixed(order, fixed))

    def add(term, count=1):
        for k, value in enumerate(term):
            total[k] += count * value

    for p in plan.parts:
        active = set(p.C)
        r = {i: rows[i]-forced[i] for i in p.u}
        c = {j: cols[j]-fixed[j] for j in p.v}
        # Rows own the overlap. A column need only contribute in unread rows.
        for i in p.R:
            if i in p.u:
                continue
            for j in read("R", i):
                if j in active:
                    add(scores.cell(i, j))
                    if j in c:
                        c[j] -= 1
        for j in p.C:
            if j in p.v:
                continue
            for i in read("C", j):
                if i in p.u:
                    add(scores.cell(i, j))
                    r[i] -= 1
        if sum(r.values()) != sum(c.values()):
            raise ValueError("residual totals")
        _finish(p, r, c, scores, add)
    return tuple(total)
