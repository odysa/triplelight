"""Check six-order rank operations using only three selected role-leading orders."""
from bisect import bisect_left, bisect_right
from collections import Counter
from itertools import product, permutations
from operator import itemgetter

from separable_model import parse


AXES = range(3)
ORDERS = tuple(permutations(AXES))


class Pair:
    """Explicit tiny arrays for rank conversion, box counts and quantile access."""
    def __init__(self, rows, directions):
        self.n = len(rows)
        self.order = directions
        self.sorted = [sorted(rows, key=itemgetter(*p)) for p in directions]
        self.ranks = [{row: i for i, row in enumerate(axis)} for axis in self.sorted]
        self.values = [[r[k] for r in self.sorted[k]] for k in AXES]

    def window(self, k, lo, hi):
        a = bisect_left(self.values[k], lo)
        b = bisect_right(self.values[k], hi)
        return a, max(a, b)

    def fixed(self, k, value):
        return self.window(k, value, value)

    def box(self, a, span, b, other):
        return [x for x in self.sorted[a][slice(*span)]
                if other[0] <= self.ranks[b][x] < other[1]]

    def recover(self, order, position):
        x, y, _ = order
        run = self.fixed(x, self.values[x][position])
        return self.box(y, (0, self.n), x, run)[position-run[0]]

    def rank(self, order, row):
        x, y, _ = order
        run = self.fixed(x, row[x])
        return run[0] + len(self.box(y, (0, self.ranks[y][row]), x, run))

    def query(self, order, prefix, lo, hi):
        x, y, _ = order
        fixed = dict(zip(order, prefix))
        if not prefix:
            return [self.recover(order, i) for i in range(*self.window(x, lo, hi))]
        span = self.fixed(x, fixed[x])
        if len(prefix) == 1:
            return self.box(y, self.window(y, lo, hi), x, span)
        _, b, c = self.order[x]
        def interval(k):
            return self.fixed(k, fixed[k]) if k in fixed else self.window(k, lo, hi)
        hit = self.box(x, span, b, interval(b))
        if not hit:
            return []
        joined = self.ranks[x][hit[0]], self.ranks[x][hit[-1]]+1
        assert joined[1]-joined[0] == len(hit)
        return self.box(x, joined, c, interval(c))


def verify(rows, directions, tally):
    index = Pair(rows, directions)
    for order in ORDERS:
        expected = sorted(rows, key=itemgetter(*order))
        for j, row in enumerate(expected):
            assert index.recover(order, j) == row
            assert index.rank(order, row) == j
            tally["ranks"] += 1
        for length in range(4):
            prefixes = {tuple(row[k] for k in order[:length]) for row in rows}
            prefixes.add((99,)*length)
            for prefix in prefixes:
                for lo, hi in ((0, 99), (0, 0), (1, 1), (1, 99), (1, 0)):
                    if length == 3 and lo+hi != 99:
                        continue
                    target = [r for r in expected if tuple(r[k] for k in order[:length]) == prefix
                              and (length == 3 or lo <= r[order[length]] <= hi)]
                    assert index.query(order, prefix, lo, hi) == target
                    tally["visits"] += 1
    tally["indexes"] += 1


def intervals(rows, orders):
    result = set()
    ranks = [{row:i for i,row in enumerate(sorted(rows, key=itemgetter(*p)))} for p in orders]
    for i in range(len(rows)):
        for j in range(i+2, len(rows)+1):
            if all(max(x)-min(x)+1 == j-i
                   for x in ([r[row] for row in rows[i:j]] for r in ranks)):
                result.add((i, j))
    return result


def separations():
    lead = ORDERS[0], ORDERS[2], ORDERS[4]
    for m in range(2, 25):
        n = 2*m
        outside_in = [j for i in range(m) for j in (i, n-i-1)]
        rows = [(i, int(i >= m), outside_in.index(i)) for i in range(n)]
        assert intervals(rows, ORDERS) == {(0, n), (1, n)}
        assert len(intervals(rows, lead)) == n-1
        rows = [(3*i+s, 2*i+p, 3*i+o) for i in range(m)
                for s,p,o in [(0, 0, 2), (1, 0, 0), (2, 1, 1)]]
        assert len(list(parse(rows, len(rows)))) == m+1
        for i in range(m):
            group = rows[3*i:3*i+3]
            assert intervals(group, lead) == {(0,3), (1,3)}
            assert intervals(group, ORDERS) == {(0,3)}


def main():
    tally = Counter()
    cube = list(product(range(2), repeat=3))
    choices = [[p for p in ORDERS if p[0] == i] for i in AXES]
    for mask in range(1 << len(cube)):
        rows = [row for i, row in enumerate(cube) if mask >> i & 1]
        for directions in product(*choices):
            verify(rows, directions, tally)
    separations()
    print(*(tally[k] for k in ("indexes", "ranks", "visits")))


if __name__ == "__main__":
    main()
