"""Incremental grid scheduler. Inputs arrive only after a cell has been chosen."""


class Frontier:
    def __init__(self, m, n, external=False):
        self.external = external
        if m < 1 or n < 1:
            raise ValueError("expected two live axes")
        self.f = [0] * m
        self.b = [0] * n
        self.x = [0] * m
        self.y = [0] * n
        self.i = self.j = 0
        self.row_kept = self.col_kept = 0
        self.cross = {}
        self.peak = self.delta = 0

    def amounts(self):
        if self.i == len(self.x) or self.j == len(self.y):
            return 0, self.row_kept, self.col_kept
        i, j = self.i, self.j
        p, q = self.cross.get((i, j), (self.f[i], self.b[j]))
        r = self.f[i] - p + sum(self.b[j + 1 :]) + self.row_kept
        c = self.b[j] - q + sum(self.f[i + 1 :]) + self.col_kept
        return p + q, r, c

    def next(self):
        i, j = self.i, self.j
        if i == len(self.x) and j == len(self.y):
            return None
        if (i, j) not in self.cross:
            return i, j
        if self.external:
            r = sum(self.b[j + 1 :]) + self.row_kept
            c = sum(self.f[i + 1 :]) + self.col_kept
        else:
            _, r, c = self.amounts()
        if r <= c:
            return i, self.x[i]
        return self.y[j], j

    def serve(self, i, j, first, second, keep_x=0, keep_y=0):
        if self.next() != (i, j) or self.x[i] != j or self.y[j] != i:
            raise ValueError("illegal choice")
        row_end = j + 1 == len(self.y)
        col_end = i + 1 == len(self.x)
        if (
            first < self.f[i]
            or second < self.b[j]
            or not 0 <= keep_x <= first
            or not 0 <= keep_y <= second
            or (not row_end and keep_x)
            or (not col_end and keep_y)
        ):
            raise ValueError("invalid growth or release")
        self.delta = max(self.delta, first - self.f[i] + second - self.b[j])
        self.f[i], self.b[j] = first, second
        self.x[i] += 1
        self.y[j] += 1
        self.cross[i, j] = first, second
        pre = self.amounts()
        self.peak = max(self.peak, sum(pre))
        if row_end:
            assert self.i == i
            self.row_kept += keep_x
            self.i += 1
            for c in range(self.j, len(self.y)):
                self.cross.pop((i, c))
        if col_end:
            assert self.j == j
            self.col_kept += keep_y
            self.j += 1
            for r in range(self.i, len(self.x)):
                self.cross.pop((r, j))
        return pre


def run(f, b, x, y, external=False):
    frontier = Frontier(len(f), len(b), external)
    order = []
    tests = []
    while (cell := frontier.next()) is not None:
        i, j = cell
        order.append(cell)
        before = frontier.amounts()
        pre = frontier.serve(
            i,
            j,
            f[i][j],
            b[j][i],
            x[i] if j == len(b) - 1 else 0,
            y[j] if i == len(f) - 1 else 0,
        )
        tests.append((before, pre, frontier.amounts()))
    return frontier.peak, frontier.delta, order, tests
