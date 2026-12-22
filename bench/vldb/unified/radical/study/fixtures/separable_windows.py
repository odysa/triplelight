"""Earliest separable suffixes and minimum paid cuts on a raw sequence."""
from collections import Counter, deque
from operator import itemgetter

from separable_model import ORDERS, instances, oracle, parse


class Maximum:
    """Range maxima for a half-open interval, with point replacement."""
    def __init__(self, leaves):
        self.n = len(leaves)
        self.data = [-1] * self.n + list(leaves)
        for i in range(self.n-1, 0, -1):
            self.data[i] = max(self.data[i*2], self.data[i*2+1])

    def set(self, i, value):
        k = self.n+i
        self.data[k] = value
        while k > 1:
            k //= 2
            self.data[k] = max(self.data[k*2], self.data[k*2+1])

    def maximum(self, left, right):
        u, v, best = self.n+left, self.n+right, -1
        while u < v:
            if u % 2:
                best = max(best, self.data[u])
                u += 1
            if v % 2:
                v -= 1
                best = max(best, self.data[v])
            u //= 2
            v //= 2
        return best


def ranks(rows, order):
    key = itemgetter(*order)
    result = [0]*len(rows)
    for rank, i in enumerate(sorted(range(len(rows)), key=lambda i: key(rows[i]))):
        result[i] = rank
    return result


def blockers(rows):
    """Last earlier position comparing to j differently from j-1."""
    z = [-1]*len(rows)
    for priority in ORDERS:
        key = itemgetter(*priority)
        lower, higher = [], []
        for j, row in enumerate(rows):
            v = key(row)
            while lower and key(rows[lower[-1]]) > v:
                lower.pop()
            while higher and key(rows[higher[-1]]) < v:
                higher.pop()
            if higher and lower:
                z[j] = max(z[j], min(higher[-1], lower[-1]))
            higher.append(j)
            lower.append(j)
    return z


def earliest(rows):
    n = len(rows)
    active = [[] for _ in rows]
    for j, z in enumerate(blockers(rows)):
        if z >= 0:
            active[z].append(j)
    forbidden = [-1]*n
    for priority in ORDERS:
        values = ranks(rows, priority)
        upper = Maximum(values)
        lower = Maximum([n-v for v in values])
        rightmost = Maximum([-1]*n)
        for z in range(n):
            rightmost.set(values[z], z)
            for j in active[z]:
                left = n-lower.maximum(z+1, j+1)
                right = upper.maximum(z+1, j+1)
                forbidden[j] = max(forbidden[j], rightmost.maximum(left+1, right))
    first = 0
    for x in forbidden:
        first = max(first, x+1)
        yield first


def windows(rows, cap):
    """Block at cap boundaries with one overlapping predecessor block."""
    for start in range(0, len(rows), cap):
        base = max(0, start-cap)
        for j, first in enumerate(earliest(rows[base:start+cap]), base):
            if j >= start:
                yield max(base + first, j+1-cap)


def optimal(low, charges):
    candidates = deque()
    prev = [(0, 0)]
    for j, first in enumerate(low):
        item = (prev[j][0]+charges[j], j)
        while candidates and item[0] < candidates[-1][0]:
            candidates.pop()
        candidates.append(item)
        while candidates[0][1] < first:
            candidates.popleft()
        prev.append(candidates[0])
    starts, end = [], len(low)
    while end:
        end = prev[end][1]
        starts.append(end)
    return prev[-1][0], starts[::-1]


def verify(rows, cap, totals):
    n = len(rows)
    got = list(windows(rows, cap))
    want = []
    minimum = oracle(rows, cap, want)
    assert got == want
    value, cuts = optimal(got, [1]*n)
    assert value == len(cuts) == minimum
    greedy = [node[0] for node, _ in parse(rows, cap)]
    assert len(greedy) == minimum
    # A new packet can force an extra coordinate header.
    break_cost = [1+3*int(j>0 and rows[j-1][:2] == rows[j][:2]) for j in range(n)]
    fixed = [1+((53*j+3*n) % 11) for j in range(n)]
    totals["instances"] += 1
    totals["positions"] += n
    for kind, charges in (("header",break_cost), ("irregular",fixed)):
        fee, breaks = optimal(got, charges)
        dp = [0]
        for j, first in enumerate(want):
            dp.append(min(dp[i]+charges[i] for i in range(first,j+1)))
        assert fee == dp[-1] == sum(charges[i] for i in breaks)
        for left, end in zip(breaks, breaks[1:]+[n]):
            assert left >= want[end-1]
        price = sum(charges[i] for i in greedy)
        assert fee <= price
        totals[kind] += fee < price
        totals[kind+"_more"] += len(breaks) > minimum and fee < price


def main():
    tally = {}
    for name, rows in instances():
        totals = tally.setdefault(name, Counter())
        verify(rows, 16, totals)
        if name == "ties":
            verify(rows, 4, totals)
    for name, stats in tally.items():
        print(name, *(stats[k] for k in ("instances", "positions", "header", "header_more",
                                         "irregular", "irregular_more")))


if __name__ == "__main__":
    main()
