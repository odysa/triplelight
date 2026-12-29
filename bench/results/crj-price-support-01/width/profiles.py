"""Rational breakpoint checks of the two lower constructions."""

import json
from fractions import Fraction as Q

V = Q(501, 500)


def shape(knots, f):
    y = [f(t) for t in knots]
    slopes = [(b - a) / (v - u) for a, b, u, v in zip(y, y[1:], knots, knots[1:])]
    assert y[0] == 0 and knots[0] == 0
    assert slopes == sorted(slopes, reverse=True) and min(slopes) >= 0


def price_dot(law, f):
    return sum(v * f(x) for x, v in law.items())


class Local:
    def __init__(self, K, m, a, price):
        self.m = m
        self.A = A = 32**a
        self.X = X = 2 * m * 1024**a
        self.u = X // (2 * m)
        self.offset = (K - 1 - a) * m
        self.caps = [Q(X) * (1 + Q(i, m)) for i in range(m + 1)]
        assert all(x.denominator == 1 for x in self.caps)
        self.M = M = price_dot(price, lambda k: A * self.z(k))
        assert 1 <= M < Q(11, 10)
        tail = sum(Q(1, 32**i) for i in range(1, K - a))
        phi = []
        for i in range(m + 1):
            raw = sum(Q(min(i, j), m) for j in range(m + 1)) / (m + 1)
            phi.append((raw + tail * Q(i, m)) / (1 + tail))
        self.phi = phi
        self.d = d = [b - a for a, b in zip(phi, phi[1:])] + [0]
        assert d == sorted(d, reverse=True) and d[0] <= Q(1, m)
        self.y = y = phi[-1]
        assert Q(1, 2) <= y <= Q(33, 64)
        self.Y = Y = X * (1 + y)
        self.counts = [0] * (m + 1)
        for J in range(K * m + 1):
            self.counts[self.local(J)] += 1
        knots = sorted(
            set([Q(0), Y] + self.caps + [Q(X, 2) + i * self.u for i in range(m)])
        )
        i = knots.index(Y)
        self.left = (self.h(Y) - self.h(knots[i - 1])) / (Y - knots[i - 1])
        self.right = (self.h(knots[i + 1]) - self.h(Y)) / (knots[i + 1] - Y)
        assert self.left - self.right >= Q(497 * A, X)
        for f in [self.p, self.h, self.L, self.R]:
            shape(knots, f)
        for j in range(m + 1):
            shape(knots, lambda k: self.P(j, k))
        for k in knots[1:]:
            rows = [self.P(j, k) for j in range(m + 1)]
            p = self.p(k)
            c = A * self.z(k)
            assert p == min(rows) and max(rows) - p <= c <= p <= 3 * c
            if k >= X:
                for j in range(m + 1):
                    assert rows[j] == A * (
                        1 + min(self.x(k), Q(j, m)) + y - phi[j]
                    ) + self.H(k)
            h = self.h(k)
            assert min(self.L(k), self.R(k)) == h
            assert max(self.L(k), self.R(k)) - h <= 500 * c
            assert c <= 500 * p - h < 6 * c
        assert (
            len({price_dot(price, lambda k: self.P(j, k)) for j in range(m + 1)}) == 1
        )
        self.penalty = min(
            price_dot(price, lambda k: f(k) - 500 * self.p(k)) for f in [self.L, self.R]
        )
        assert self.penalty >= 40
        self.knots = knots

    def local(self, J):
        return min(self.m, max(0, J - self.offset))

    def z(self, k):
        return min(Q(1), Q(k, self.X))

    def x(self, k):
        return min(Q(1), max(Q(0), Q(k, self.X) - 1))

    def H(self, k):
        return self.A * self.d[0] * min(k, self.X // 2) / self.u

    def P(self, j, k):
        total = min(Q(k, self.X), 1 + Q(j, self.m))
        for i in range(1, self.m + 1):
            owners = self.X // 2 + self.u * max(0, i - j)
            total += (self.d[i - 1] - self.d[i]) * min(k, owners) / self.u
        return total * self.A

    def p(self, k):
        return self.A * (self.z(k) + min(self.x(k), self.y)) + self.H(k)

    def mean(self, k):
        return sum(n * self.P(j, k) for j, n in enumerate(self.counts)) / sum(
            self.counts
        )

    def h(self, k):
        return self.mean(k) / V + (1000 / V - 501) * self.p(k)

    def L(self, k):
        return (
            self.h(k)
            if k <= self.Y
            else self.h(self.Y) + self.left * (min(k, 2 * self.X) - self.Y)
        )

    def R(self, k):
        if k >= self.Y:
            return self.h(k)
        a = self.h(self.Y) + self.right * (max(self.X, k) - self.Y)
        if k >= self.X:
            return a
        return self.h(k) + (a - self.h(self.X)) * self.z(k)


def scales(K, m):
    price = {
        Q(2 * 1024**a * (m + i)): Q(1, 32**a * (m + 1))
        for a in range(K)
        for i in range(m + 1)
    }
    blocks = [Local(K, m, a, price) for a in range(K)]
    width = 6 * sum(z.X for z in blocks) + 1
    assert width <= 13 * m * 1024 ** (K - 1)
    pts = sorted(set(x for b in blocks for x in b.knots))
    rows = {}
    floor = {}
    s = K * (m - 1) // 2
    keep = range(0, 2 * s, 2) if s else range(1)
    for k in pts:
        rows[k] = [
            sum(b.P(b.local(J), k) + 1000 * b.p(k) for b in blocks)
            for J in range(K * m + 1)
        ]
        assert min(rows[k]) == sum(1001 * b.p(k) for b in blocks)
        floor[k] = sum(501 * b.p(k) + min(500 * b.p(k), b.L(k), b.R(k)) for b in blocks)
        assert sum(rows[k]) == V * floor[k] * len(rows[k])
    B = price_dot(price, floor.get)
    assert B < 3400 * K
    assert all(
        price_dot(price, lambda k: rows[k][j]) == V * B for j in range(K * m + 1)
    )
    Z = {k: sum(rows[k][j] for j in keep) / len(keep) - V * floor[k] for k in price}
    missing = 0
    for b in blocks:
        ks = b.caps
        for i in range(1, m):
            if b.offset + i not in keep:
                missing += 1
                assert Z[ks[i - 1]] - 2 * Z[ks[i]] + Z[ks[i + 1]] == Q(
                    b.A, m * (K * m + 1)
                )
    norm = price_dot(price, lambda k: abs(Z[k]))
    assert norm >= Q(missing, 4 * m * (m + 1) * (K * m + 1)) >= Q(1, 36 * m * m)
    return dict(
        K=K,
        m=m,
        width=width,
        positions=len(pts),
        minimum_helper_penalty=str(min(b.penalty for b in blocks)),
        norm=str(norm),
        checked_kinks=missing,
    )


def additive(m, L):
    X = L * L
    assert X % m == 0 and L >= 100
    grid = [1 + Q(i, m) for i in range(m + 1)]
    p = Q(1, X)
    ids = range(m + 1)
    pts = [p] + grid
    steps = {i: Q(m - i + 1, m * (m + 1) * (L + 1)) for i in range(1, m + 1)}

    def A(j, k):
        return (
            10 * min(k, 1)
            + 4 * min(k, 2)
            + min(k, grid[j])
            + sum(v for i, v in steps.items() if i > j)
        )

    def mean(k):
        return sum(A(j, k) for j in ids) / (m + 1)

    price = {x: Q(1, m + 1) for x in grid}
    price[p] = L
    J = Q(35, 2) + Q(15, L)
    assert all(price_dot(price, lambda k: A(j, k)) == J for j in ids)
    B = {x: mean(x) * 10 / L for x in grid}
    B[p] = (J - sum(B.values()) / (m + 1)) / L
    assert price_dot(price, B.get) == J
    shape([Q(0)] + pts, lambda k: B[k] - sum(steps.values()) if k else Q(0))
    b = {k: min(B[k], *(A(j, k) for j in ids)) for k in pts}
    assert b[p] == A(m, p) and all(b[x] == B[x] for x in grid)
    v = J / price_dot(price, b.get)
    assert Q(L, 14) < v < Q(L, 10)
    share = (v - 1) / (Q(L, 10) - 1)
    assert 0 < share < 1
    assert all(share * mean(k) + (1 - share) * B[k] == v * b[k] for k in pts)
    kinks = 0
    for i in range(1, m):
        for j in ids:
            if j == i:
                continue
            for y in (Q(0), Q(5, 7), Q(1)):

                def Z(t):
                    k = grid[t]
                    return y * B[k] + (1 - y) * A(j, k) - v * b[k]

                assert (
                    Z(i - 1) - 2 * Z(i) + Z(i + 1)
                    == (v - y) * 10 / (L * m * (m + 1))
                    >= Q(1, 2 * m * (m + 1))
                )
                kinks += 1
    return dict(
        m=m,
        L=L,
        width=5 * X,
        value=str(v),
        checked_kinks=kinks,
        loss_floor=str(Q(L, 40000 * m * m)),
    )


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run with assertions enabled.")
    tree = [scales(K, m) for K, m in ((1, 2), (1, 5), (2, 3), (3, 4), (4, 5), (5, 6))]
    high = [
        additive(m, L)
        for m, L in ((2, 100), (3, 102), (5, 100), (7, 105), (12, 600), (17, 34000))
    ]
    print(json.dumps(dict(tree=tree, high=high), indent=2, sort_keys=True))
