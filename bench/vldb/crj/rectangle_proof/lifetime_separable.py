"""Boundary transfer for a rectangle of separable signed vertex charges."""
from bisect import bisect_left, bisect_right
from itertools import accumulate


class _Max:
    def __init__(self, seq):
        self.n = len(seq)
        self.size = 1 << (self.n-1).bit_length()
        self.t = [min(seq)-1]*(2*self.size)
        self.t[self.size:self.size+self.n] = seq
        for k in range(self.size-1, 0, -1):
            self.t[k] = max(self.t[2*k], self.t[2*k+1])

    def _select(self, node, target):
        while node < self.size:
            node *= 2
            node += int(self.t[node] < target)
        return node-self.size

    def select(self, lo, hi, target):
        """An index in the closed interval whose value reaches the target."""
        lo, hi = lo+self.size, hi+self.size+1
        while lo < hi:
            if lo & 1:
                if self.t[lo] >= target:
                    return self._select(lo, target)
                lo += 1
            if hi & 1:
                hi -= 1
                if self.t[hi] >= target:
                    return self._select(hi, target)
            lo //= 2
            hi //= 2
        return None

    def last_good(self, start, cap):
        """Right edge of first contiguous run from here with all values ≤ cap."""
        lo = start+self.size
        while True:
            while not lo & 1:
                lo //= 2
            if self.t[lo] > cap:
                while lo < self.size:
                    lo *= 2
                    lo += int(self.t[lo] <= cap)
                return lo-self.size-1
            lo += 1
            if not lo & (lo-1):
                return self.n-1


def _envelope(x, y, budget):
    """Farthest horizontal and vertical projections from every start on y[0]."""
    highs = list(accumulate(y, max))
    lows = list(accumulate(y, min))
    tree = _Max(x)
    bounds = [(-1, -1)]*len(x)
    stack = []
    for i in range(len(x)-1, -1, -1):
        while stack and x[stack[-1]] >= x[i]:
            stack.pop()
        top = bisect_right(highs, budget-x[i])-1
        if top >= 0:
            right = tree.last_good(i, budget-lows[top])
            if stack and right >= stack[-1]:
                bounds[i] = bounds[stack[-1]]
            else:
                bounds[i] = right, top
        stack.append(i)
    return bounds


def _exits(x, y, budget, entries, bx, by, opposite, lateral):
    n, m = len(x)-1, len(y)-1
    if not any(entries):
        return
    reach = _envelope(x, y, budget)
    top = _Max([u if entries[i] and v == m else -1 for i, (u, v) in enumerate(reach)])
    side = _Max([v if entries[i] and u == n else -1 for i, (u, v) in enumerate(reach)])
    lo, hi = 0, -1
    small, big = min(y), max(y)
    for f, value in enumerate(x):
        if value+small > budget:
            lo = f+1
        if value+big <= budget:
            hi = f
        u, v = bx[n-f]
        if v == m:
            index = top.select(max(lo, n-u), hi, f)
            if index is not None:
                opposite[f] = entries[index]

    maxima = list(accumulate(reversed(x), max))
    neg_min = list(accumulate((-v for v in reversed(x)), max))
    small = big = y[0]
    for g, value in enumerate(y):
        small, big = min(small, value), max(big, value)
        lo = n+1-bisect_right(maxima, budget-small)
        hi = n-bisect_left(neg_min, big-budget)
        u, v = by[m-g]
        if u == m:
            index = side.select(max(lo, n-v), hi, g)
            if index is not None:
                lateral[g] = entries[index]


def transfer(x, y, budget, top, left):
    """Carry one feasible entry label per exit through x[i]+y[j]≤budget."""
    if len(x) != len(top) or len(y) != len(left):
        raise ValueError("one entry bit per position")
    bottom, right = [False]*len(x), [False]*len(y)
    if any(top) or any(left):
        bx = _envelope(x[::-1], y[::-1], budget)
        by = _envelope(y[::-1], x[::-1], budget)
        _exits(x, y, budget, top, bx, by, bottom, right)
        _exits(y, x, budget, left, by, bx, right, bottom)
    return bottom, right
