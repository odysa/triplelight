"""Exact primal or separating certificate for each permitted set of whole-column histories."""

from fractions import Fraction as Q


def allowed(mask):
    while mask:
        x = mask & -mask
        yield x.bit_length() - 1
        mask -= x


def certify(columns, target, support):
    d = len(target)
    lookup = list(allowed(support))
    originals = [columns[j] for j in lookup]
    unit = [tuple(int(i == j) for i in range(d)) for j in range(d)]
    vertices = originals + unit
    m = len(originals)
    base = list(range(m, m + d))
    inv = [list(map(Q, u)) for u in unit]

    def inner(row, col):
        return sum(x for x, y in zip(row, col, strict=True) if y)

    def vector(c):
        return [inner(row, c) for row in inv]

    visited = set()
    while True:
        assert tuple(base) not in visited
        visited.add(tuple(base))
        rhs = [sum(a * b for a, b in zip(row, target, strict=True)) for row in inv]
        assert min(rhs) >= 0
        art = [i for i, j in enumerate(base) if j >= m]
        if not sum(rhs[i] for i in art):
            return {lookup[j]: v for j, v in zip(base, rhs, strict=True) if v}
        price = [sum(inv[i][k] for i in art) for k in range(d)]
        enter = next(
            (j for j, c in enumerate(vertices) if inner(price, c) > int(j >= m)), None
        )
        if enter is None:
            return tuple(price)
        delta = vector(vertices[enter])
        _, _, ix = min((rhs[i] / r, base[i], i) for i, r in enumerate(delta) if r > 0)
        pivot = [x / delta[ix] for x in inv[ix]]
        for i, s in enumerate(delta):
            if i == ix:
                inv[i] = pivot
            elif s:
                inv[i] = [x - s * y for x, y in zip(inv[i], pivot, strict=True)]
        base[ix] = enter


def validate(cols, target, support, w):
    if type(w) is dict:
        assert w and all(support >> j & 1 and x > 0 for j, x in w.items())
        for t, b in enumerate(target):
            assert sum(x * cols[j][t] for j, x in w.items()) == b
        return True
    assert len(w) == len(target)
    assert sum(x * y for x, y in zip(w, target, strict=True)) > 0
    for k in allowed(support):
        assert sum(x * y for x, y in zip(w, cols[k], strict=True)) <= 0
    return False


class Marginals:
    def __init__(self, model):
        self.model = model
        levels = [(i, j) for i, r in enumerate(model.rows) for j in range(1, len(r))]
        self.cols = [
            (1,) + tuple(int(a[i] == j) for i, j in levels) for a in model.atoms
        ]
        self.target = (Q(1),) + tuple(model.rows[i][j] for i, j in levels)
        self.evidence = {}

    def check(self, mask):
        if mask not in self.evidence:
            witness = certify(self.cols, self.target, mask)
            self.evidence[mask] = witness
            return validate(self.cols, self.target, mask, witness)
        return type(self.evidence[mask]) is dict


class Hull(Marginals):
    def __init__(self, model):
        super().__init__(model)
        blocks = {}
        for t, support in enumerate(model.allow):
            if support != model.all:
                blocks.setdefault(support, []).append(t)
        self.rules = list(blocks)
        self.groups = list(blocks.values())
        self.free = len(model.allow) - sum(map(len, self.groups))
        self.survive = [model.all]
        self.accept = [self.check(model.all)]
        assert self.accept[0]
        self.reject = []
        for m in range(1, 1 << len(self.rules)):
            low = m & -m
            support = self.survive[m - low] & self.rules[low.bit_length() - 1]
            self.survive.append(support)
            ok = self.check(support)
            self.accept.append(ok)
            if not ok and all(self.accept[m ^ (1 << j)] for j in allowed(m)):
                self.reject.append(m)
        for m, answer in enumerate(self.accept):
            assert answer == (not any(m & h == h for h in self.reject))
