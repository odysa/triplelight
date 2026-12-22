"""Exact dense lifetime oracle from a sparse ledger of nonzero clock growth."""
from collections import Counter

from .lifetime_separable import transfer


def _axis(growth, refund):
    signed = [0]
    for charge, drop in zip(growth, refund, strict=True):
        high = signed[-1]+charge
        signed.extend((high, high-drop))
    return signed


def _peaks(values):
    out = [False]*(2*len(values)-1)
    out[::2] = values
    return out


def _empty(x, y, limit, top, left, stats):
    """Solve a block containing no positive growth at an interior pair."""
    stats["empty"] += 1
    stats["perimeter"] += len(top)+len(left)
    if not (any(top) or any(left)) or min(x)+min(y) > limit:
        stats["empty_blocked"] += 1
        return [False]*len(top), [False]*len(left)
    if max(x)+max(y) <= limit:
        stats["empty_open"] += 1
        start = 0 if any(left) else top.index(True)
        front = 0 if any(top) else left.index(True)
        return ([False]*start+[True]*(len(top)-start),
                [False]*front+[True]*(len(left)-front))
    stats["transfers"] += 1
    stats["vertices"] += len(x)+len(y)
    bottom, right = transfer(x, y, limit, _peaks(top), _peaks(left))
    return bottom[::2], right[::2]


def _hot(points, cols, row_fee, col_drop, incoming, base, limit, top):
    """One occupied row across a stripe. Propagate its top then advance the row."""
    width = len(cols)
    down = [False]*(width+1)
    down[0] = incoming
    can = False
    charges = [0]*width
    for k, value in points:
        charges[k] = value
    for k in range(width):
        can |= top[k]
        down[k] |= can and base+row_fee <= limit
        base += cols[k]
        can &= base <= limit
        base -= col_drop[k]
        row_fee -= charges[k]
        cols[k] -= charges[k]
    can |= top[width]
    down[width] = can and base+row_fee <= limit
    return down, can, row_fee


class Activation:
    """Only demand dimensions, sorted positive arrivals, and final retentions."""
    def __init__(self, m, n, points, rest=None):
        if min(m, n) < 1:
            raise ValueError("need a nonempty product")
        self.m, self.n = m, n
        self.rows, self.cols = [0]*m, [0]*n
        self.points = []
        rf, cf = [0]*m, [0]*n
        prior = (-1, -1)
        for i, j, x, y in points:
            if (not 0 <= i < m or not 0 <= j < n or (i, j) <= prior
                    or min(x, y) < 0 or x+y == 0):
                raise ValueError("need ordered positive cells")
            prior = (i, j)
            self.points.append((i, j, x+y))
            self.rows[i] += x+y
            self.cols[j] += x+y
            rf[i] += x
            cf[j] += y
        if rest is not None:
            _deduct(rf, rest[0])
            _deduct(cf, rest[1])
        self.refunds = rf, cf

    def _stripe(self, lo, hi, groups, rows, left, base, limit, stats):
        w = hi-lo
        rf, cf = self.refunds
        cols, drop = self.cols[lo:hi], cf[lo:hi]
        top = [left[0]]+[False]*w
        right = [False]*(self.m+1)
        start = 0
        groups.append((self.m, []))
        for i, points in groups:
            if start < i:
                x = _axis(cols, drop)
                y = _axis(rows[start:i], rf[start:i])
                top, right[start:i+1] = _empty(x, y, limit-base, top, left[start:i+1], stats)
                base += y[-1]
            if i == self.m:
                break
            stats["hot"] += 1
            stats["hot_cells"] += w
            old = rows[i]
            top, right[i], rows[i] = _hot(points, cols, old, drop, left[i+1],
                                           base, limit, top)
            base += old-rf[i]
            start = i+1
        # All row purchases have been made. Remaining column releases are free.
        right[-1] = any(top)
        return right

    def ranges(self, width=None):
        """Partition at the first width times occupied rows exceeding m."""
        m, n = self.m, self.n
        if width is not None:
            if width <= 0:
                raise ValueError("need positive stripe width")
            return [*range(0, n, width), n]
        by_col = [[] for _ in range(n)]
        for i, j, _ in self.points:
            by_col[j].append(i)
        cuts = [0]
        seen = [-1]*m
        count = start = 0
        for j, partners in enumerate(by_col):
            for i in partners:
                if seen[i] != start:
                    seen[i] = start
                    count += 1
            if (j+1-start)*count > m:
                cuts.append(j)
                start = j
                count = len(partners)
                for i in partners:
                    seen[i] = start
        return cuts+[n]

    def _group(self, width):
        cuts = self.ranges(width)
        groups = [(lo, hi, []) for lo, hi in zip(cuts, cuts[1:])]
        stripe = [k for k, (lo, hi, _) in enumerate(groups) for _ in range(lo, hi)]
        for i, j, cost in self.points:
            lo, _, runs = groups[stripe[j]]
            if not runs or runs[-1][0] != i:
                runs.append((i, []))
            runs[-1][1].append((j-lo, cost))
        return groups

    def possible(self, limit, *, width=None, stats=None):
        if limit < 0:
            return False
        if stats is None:
            stats = Counter()
        stats["decisions"] += 1
        base = 0
        left = [True]+[False]*self.m
        rows = self.rows.copy()
        for lo, hi, runs in self._group(width):
            stats["stripes"] += 1
            left = self._stripe(lo, hi, runs, rows, left, base, limit, stats)
            if not any(left):
                return False
            base += sum(self.cols[lo:hi])-sum(self.refunds[1][lo:hi])
        return left[-1]

    def exact(self, *, stats=None):
        low = sum(self.rows)-sum(map(sum, self.refunds))
        high = sum(self.rows)
        while low < high:
            pivot = (low+high)//2
            if self.possible(pivot, stats=stats):
                high = pivot
            else:
                low = pivot+1
        return low


def _deduct(fees, residue):
    for i, (total, paid) in enumerate(zip(fees, residue, strict=True)):
        if not 0 <= paid <= total:
            raise ValueError("invalid retention")
        fees[i] -= paid
