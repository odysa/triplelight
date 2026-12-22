"""Exact dense lifetime oracle from a sparse ledger of nonzero clock growth."""
from bisect import insort
from collections import Counter
from copy import copy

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


def _open(edge, side):
    # The first enabled port on the adjacent side can reach the entire exit.
    current = next((label for label in side if label), False)
    labels = []
    for incoming in edge:
        current = current or incoming
        labels.append(current)
    return labels


def _empty(x, y, limit, top, left, stats):
    """Solve a block containing no positive growth at an interior pair."""
    stats["empty"] += 1
    stats["perimeter"] += len(top)+len(left)
    if not (any(top) or any(left)) or min(x)+min(y) > limit:
        stats["empty_blocked"] += 1
        return [False]*len(top), [False]*len(left)
    if max(x)+max(y) <= limit:
        stats["empty_open"] += 1
        return _open(top, left), _open(left, top)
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
        can = can or top[k]
        if base+row_fee <= limit:
            down[k] = down[k] or can
        base += cols[k]
        if base > limit:
            can = False
        base -= col_drop[k]
        row_fee -= charges[k]
        cols[k] -= charges[k]
    can = can or top[width]
    down[width] = can if base+row_fee <= limit else False
    return down, can, row_fee


class Activation:
    """Only demand dimensions, sorted positive arrivals, and final retentions."""
    def __init__(self, m, n, points, rest=None):
        if min(m, n) < 1:
            raise ValueError("need a nonempty product")
        self.m, self.n = m, n
        self._base = 0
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
        # A recursive subproblem may still owe purchases below its bottom edge.
        can = False
        for k, amount in enumerate(cols):
            can = can or top[k]
            base += amount
            if base > limit:
                can = False
            base -= drop[k]
        right[-1] = can or top[-1]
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

    def _group(self, width, marker):
        cuts = self.ranges(width)
        if marker is not None and marker not in cuts:
            insort(cuts, marker)
        groups = [(lo, hi, []) for lo, hi in zip(cuts, cuts[1:])]
        stripe = [k for k, (lo, hi, _) in enumerate(groups) for _ in range(lo, hi)]
        for i, j, cost in self.points:
            lo, _, runs = groups[stripe[j]]
            if not runs or runs[-1][0] != i:
                runs.append((i, []))
            runs[-1][1].append((j-lo, cost))
        return groups

    def _exit(self, limit, width, stats, marker=None):
        if limit < self._base:
            return False
        if stats is None:
            stats = Counter()
        stats["decisions"] += 1
        base = self._base
        left = [True]+[False]*self.m
        rows = self.rows.copy()
        for lo, hi, runs in self._group(width, marker):
            if lo == marker:
                left = [i+1 if reached else False for i, reached in enumerate(left)]
            stats["stripes"] += 1
            left = self._stripe(lo, hi, runs, rows, left, base, limit, stats)
            if not any(left):
                return False
            base += sum(self.cols[lo:hi])-sum(self.refunds[1][lo:hi])
        return left[-1]

    def possible(self, limit, *, width=None, stats=None):
        return self._exit(limit, width, stats)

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

    def _split(self, i, j):
        """Crop to the two path segments meeting at (i,j), retaining outside bills."""
        a, b = copy(self), copy(self)
        a.m, a.n = i, j
        b.m, b.n = self.m-i, self.n-j
        a.points, b.points = [], []
        a.rows, b.rows = self.rows[:i], self.rows[i:]
        a.cols, b.cols = self.cols[:j], self.cols[j:]
        rf, cf = self.refunds
        a.refunds, b.refunds = (rf[:i], cf[:j]), (rf[i:], cf[j:])
        b._base += sum(a.rows)+sum(a.cols)-sum(rf[:i])-sum(cf[:j])
        for r, c, cost in self.points:
            if r < i:
                if c < j:
                    a.points.append((r, c, cost))
                    b._base -= cost
                else:
                    b.cols[c-j] -= cost
            elif c < j:
                b.rows[r-i] -= cost
            else:
                b.points.append((r-i, c-j, cost))
        return a, b

    def _column(self, limit):
        """One column. Try each crossing while updating both boundary balances."""
        rf, cf = self.refunds
        costs = [0]*self.m
        for i, _, cost in self.points:
            costs[i] = cost
        base, col = self._base, self.cols[0]
        cut, before = None, True
        for i in range(self.m+1):
            if before and base+col <= limit:
                cut = i
            if i == self.m:
                break
            if base+col-cf[0]+self.rows[i]-costs[i] > limit:
                cut = None
            if base+self.rows[i] > limit:
                before = False
            base += self.rows[i]-rf[i]
            col -= costs[i]
        return cut

    def word(self, limit, *, stats=None):
        """A release word of budget ≤ limit, or None if the budget fails."""
        if stats is None:
            stats = Counter()
        pending, parts = [self], []
        while pending:
            tile = pending.pop()
            stats.update(tiles=1, perimeter_views=tile.m+tile.n, ledger_views=len(tile.points))
            if not tile.m:
                # This tile is a certified piece of its parent's path.
                parts.append("c"*tile.n)
            elif tile.n == 1:
                i = tile._column(limit)
                if i is None:
                    return None
                parts.append("r"*i+"c"+"r"*(tile.m-i))
            else:
                j = tile.n//2
                label = tile._exit(limit, None, stats, j)
                if not label:
                    return None
                first, last = tile._split(label-1, j)
                pending.extend((last, first))
                del first, last
        return "".join(parts)


def _deduct(fees, residue):
    for i, (total, paid) in enumerate(zip(fees, residue, strict=True)):
        if not 0 <= paid <= total:
            raise ValueError("invalid retention")
        fees[i] -= paid
