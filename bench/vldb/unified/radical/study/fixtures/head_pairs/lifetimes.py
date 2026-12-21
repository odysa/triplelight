"""Exact clock lifetime scheduling on a product of two ordered axes."""

from dataclasses import dataclass
from itertools import accumulate


@dataclass(frozen=True)
class Matrix:
    # Each entry charges all nonnegative acquisitions at this request.
    # Include both cursor increments and any irrevocably retained output.
    acquire: tuple
    rows: tuple
    cols: tuple

    @property
    def shape(self):
        return len(self.rows), len(self.cols)

    @classmethod
    def measure(cls, forward, reverse, output):
        """Incoming rows and columns give live bytes just before any release."""
        n, m = len(forward), len(reverse)
        if not n or not m or len(output) != n:
            raise ValueError("empty or incomplete matrix")

        def differences(row, length):
            if len(row) != length:
                raise ValueError("wrong axis")
            steps = [x - y for x, y in zip(row, [0, *row[:-1]], strict=True)]
            if min(steps) < 0:
                raise ValueError("clock shrank before retirement")
            return steps

        for row in output:
            if len(row) != m or min(row) < 0:
                raise ValueError("invalid persistent output")
        a = [differences(row, m) for row in forward]
        b = [differences(col, n) for col in reverse]
        return cls(
            tuple(
                tuple(a[i][j] + b[j][i] + output[i][j] for j in range(m))
                for i in range(n)
            ),
            tuple(row[-1] for row in forward),
            tuple(col[-1] for col in reverse),
        )

    def downsets(self):
        """Cost acquired in the union of the first i rows and first j columns."""
        n, m = self.shape
        total = sum(map(sum, self.acquire))
        result = [[total] * (m + 1) for _ in range(n + 1)]
        for i in reversed(range(n)):
            for j in reversed(range(m)):
                result[i][j] = (
                    result[i + 1][j]
                    + result[i][j + 1]
                    - result[i + 1][j + 1]
                    - self.acquire[i][j]
                )
        return result

    def optimize(self):
        """Bottleneck path on the lattice of release prefixes, row-first ties."""
        n, m = self.shape
        paid = self.downsets()
        x = list(accumulate(self.rows, initial=0))
        y = list(accumulate(self.cols, initial=0))
        best = [[0] * m for _ in range(n)]
        path = [[""] * m for _ in range(n)]
        for i in reversed(range(n)):
            for j in reversed(range(m)):
                released = x[i] + y[j]
                if i == n - 1 and j == m - 1:
                    best[i][j] = paid[n][m] - released
                    continue
                if i < n - 1:
                    best[i][j] = max(paid[i + 1][j] - released, best[i + 1][j])
                    path[i][j] = "R"
                if j < m - 1:
                    option = max(paid[i][j + 1] - released, best[i][j + 1])
                    if i == n - 1 or option < best[i][j]:
                        best[i][j], path[i][j] = option, "C"
        i = j = 0
        order = []
        while path[i][j]:
            axis = path[i][j]
            order.append(axis)
            i += int(axis == "R")
            j += int(axis == "C")
        return best[0][0], "".join(order)

    def expand(self, path):
        n, m = self.shape
        i = j = 0
        for axis in path:
            if axis == "R" and i < n - 1:
                for t in range(j, m):
                    yield i, t
                i += 1
            elif axis == "C" and j < m - 1:
                for s in range(i, n):
                    yield s, j
                j += 1
            else:
                raise ValueError("invalid release")
        if (i, j) != (n - 1, m - 1):
            raise ValueError("unfinished release list")
        yield i, j

    def cost(self, order, scratch=None):
        n, m = self.shape
        x, y = [0] * n, [0] * m
        live = peak = 0
        for i, j in order:
            if x[i] != j or y[j] != i:
                raise ValueError("partner order changed")
            x[i] += 1
            y[j] += 1
            live += self.acquire[i][j]
            peak = max(peak, live + (scratch[i][j] if scratch else 0))
            if x[i] == m:
                live -= self.rows[i]
            if y[j] == n:
                live -= self.cols[j]
            if live < 0:
                raise ValueError("inconsistent negative live storage")
        if min(x) != m:
            raise ValueError("missing requests")
        return peak

    def sweeps(self):
        n, m = self.shape
        rows, cols = "R" * (n - 1), "C" * (m - 1)
        return self.cost(self.expand(rows + cols)), self.cost(self.expand(cols + rows))


def threshold(n, value):
    rows = [[value if j >= i else 1 for j in range(n)] for i in range(n)]
    return Matrix.measure(rows, rows, [[0] * n for _ in rows])
