"""Odd zero-based release markers for the unit-capacity ordered product."""
from dataclasses import dataclass
from itertools import combinations
from math import comb

from .lifetime_balance import Problem


def words(a, b):
    """All interleavings of a row and b column markers."""
    for rs in combinations(range(a+b), a):
        plan = ["C"]*(a+b)
        for i in rs:
            plan[i] = "R"
        yield "".join(plan)


def size(m, n):
    a, b = (m-1)//2, (n-1)//2
    return comb(a+b, a)


@dataclass(frozen=True)
class Units:
    """First active partner of every charged clock. The last on each axis is neutral."""
    rows: tuple
    columns: tuple

    @property
    def shape(self):
        return len(self.rows)+1, len(self.columns)+1

    def cell(self, i, j):
        return (i < len(self.rows) and self.rows[i] == j,
                j < len(self.columns) and self.columns[j] == i)

    def feasible(self):
        """A horizon at the first activation suffices to test every later one."""
        least = len(self.rows)
        suffix = [least]
        for start in reversed(self.columns):
            least = min(least, start)
            suffix.append(least)
        return all(suffix[-1-first] > i for i, first in enumerate(self.rows))

    def comparator(self):
        """Produce a unit-peak release path, breaking free choices toward rows."""
        m, n = self.shape
        if not self.feasible():
            raise ValueError("unit pressure is impossible")
        last = [-1]*m
        for j, i in enumerate(self.columns):
            last[i] = j
        x = y = 0
        path = []
        while x < m-1 or y < n-1:
            if x < m-1 and last[x] < y:
                path.append("R")
                x += 1
            else:
                path.append("C")
                y += 1
        return "".join(path)

    def problem(self):
        m, n = self.shape
        a = tuple(tuple(int(j >= p) for j in range(n)) for p in (*self.rows, n))
        b = tuple(tuple(int(i >= p) for i in range(m)) for p in (*self.columns, m))
        return Problem(a, b, (0,)*m, (0,)*n, ((0,)*n,)*m)


def markers(path, stride=2):
    """Keep every stride-th occurrence of each symbol separately."""
    counts = {"R": 0, "C": 0}
    result = []
    for side in path:
        counts[side] += 1
        if counts[side] % stride == 0:
            result.append(side)
    return "".join(result)


def hidden(m, n, word):
    """The same terminal capacities for every hidden interleaving."""
    a, b = (m-1)//2, (n-1)//2
    if word.count("R") != a or word.count("C") != b:
        raise ValueError("wrong number of release markers")
    rows, columns = [n-1]*(m-1), [m-1]*(n-1)
    x = y = 0
    for side in word:
        if x == 2*a or y == 2*b:
            break
        if side == "R":
            rows[x:x+2] = y+1, y
            x += 2
        else:
            columns[y:y+2] = x+1, x
            y += 2
    return Units(tuple(rows), tuple(columns))


def _sweep(first, other, width, height, row):
    """Resume immediately after the corner, stopping on the first external hit."""
    for j in range(other+1, width):
        x, y = yield (first, j) if row else (j, first)
        outside = y if row else x
        if outside:
            # The current cell is fully committed. Every paid initial prefix
            # stays paid while the perpendicular strips retire in order.
            for k in range(other, j+1):
                for i in range(first+1, height):
                    yield (i, k) if row else (k, i)
            return first, j+1, True
    return first+1, other, False


def policy(m, n, word):
    """Yield one irreversible pair at a time. Receive only the two increments."""
    rows = [i for i, side in enumerate(word) if side == "R"]
    columns = [i for i, side in enumerate(word) if side == "C"]
    if len(rows) != (m-1)//2 or len(columns) != (n-1)//2:
        raise ValueError("invalid advice")
    # Both absent defaults to a row. A sole remaining marker takes priority.
    rows.append(len(word))
    columns.append(len(word))
    x = y = repairs = 0
    while x < m-1 and y < n-1:
        rx, cy = yield x, y
        if rx or not cy and rows[x//2] <= columns[y//2]:
            x, y, wrong = yield from _sweep(x, y, n, m, True)
        else:
            y, x, wrong = yield from _sweep(y, x, m, n, False)
        repairs += int(wrong)
    for i in range(x, m):
        for j in range(y, n):
            yield i, j
    return repairs
