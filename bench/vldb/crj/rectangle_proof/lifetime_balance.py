"""Peak live bytes under online interleavings of dense ordered endpoint prefixes."""
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
from itertools import accumulate


@dataclass(frozen=True)
class Problem:
    """Prefixes include both clocks' last live values. Drops happen after payment."""
    rows: tuple
    columns: tuple
    retained_rows: tuple
    retained_columns: tuple
    output: tuple

    def fold(self):
        """Attribute permanent outputs to their row throughout that row's life."""
        rows, retain = [], []
        for values, fees, rest in zip(self.rows, self.output, self.retained_rows, strict=True):
            sums = tuple(accumulate(fees))
            rows.append(tuple(x+y for x, y in zip(values, sums, strict=True)))
            retain.append(rest+sums[-1])
        empty = ((0,)*len(self.columns),)*len(rows)
        return Problem(tuple(rows), self.columns, tuple(retain), self.retained_columns, empty)

    def price(self, i, j):
        a, b = self.rows[i], self.columns[j]
        return (a[j]-(a[j-1] if j else 0)
                + b[i]-(b[i-1] if i else 0)+self.output[i][j])

    def exact(self, scratch=None):
        """Independent all-ideals DP, with explicit pre-release occupancy."""
        m, n = len(self.rows), len(self.columns)
        fees = [tuple(accumulate(row, initial=0)) for row in self.output]

        @lru_cache(None)
        def dp(lengths):
            if lengths[-1] == n:
                return 0
            heights = [0]*n
            resident = 0
            for i, k in enumerate(lengths):
                resident += fees[i][k]
                if k:
                    resident += self.retained_rows[i] if k == n else self.rows[i][k-1]
                    for j in range(k):
                        heights[j] += 1
            for j, k in enumerate(heights):
                if k:
                    resident += self.retained_columns[j] if k == m else self.columns[j][k-1]
            best = None
            for i, j in enumerate(lengths):
                if j == n or heights[j] != i:
                    continue
                charge = resident+self.price(i, j)+(scratch.get((i, j), 0) if scratch else 0)
                successor = lengths[:i]+(j+1,)+lengths[i+1:]
                peak = max(charge, dp(successor))
                best = peak if best is None else min(best, peak)
            return best

        value = dp((0,)*m)
        dp.cache_clear()
        return value


def _check(test, message):
    if not test:
        raise ArithmeticError(message)


def replay(p, opt, *, tie=0, external=True, monotone=True, scratch=None, observe=None):
    """Recompute arms from paid prefixes. The optional audit log has no policy role."""
    m, n = len(p.rows), len(p.columns)
    a, b = [0]*m, [0]*n
    x = y = price = peak = delta = 0
    s = Counter()
    charged = {}
    u = p.output
    separate = any(map(sum, u))
    first = second = 0

    def arms():
        # A single corner has been served. The only other cells off the
        # completed strips lie in the two contiguous arms through this corner.
        col = sum(p.columns[j][b[j]-1] for j in range(y+1, n) if b[j])
        row = sum(p.rows[i][a[i]-1] for i in range(x+1, m) if a[i])
        left = sum(p.retained_rows[:x])+col
        right = sum(p.retained_columns[:y])+row
        if not separate:
            _check((left, right) == (first, second), "external sums")
        for (i, j), arm in charged.items():
            if (i, j) == (x, y):
                continue
            if arm == 0:
                _check(i <= x, "unearned row output")
                left += u[i][j]
            else:
                _check(arm == 1 and j <= y, "unearned column output")
                right += u[i][j]
        fx, fy = p.rows[x][y], p.columns[y][x]
        base = fx+fy+u[x][y]
        r = left+p.rows[x][a[x]-1]-fx
        c = right+p.columns[y][b[y]-1]-fy
        _check(price == base+r+c, "load decomposition")
        if monotone:
            _check(base+min(r, c) <= opt, "offline release bound")
            _check(max(r, c) <= opt+(0 if external else delta), "arm bound")
        return r, c, left, right

    for _ in range(m*n):
        if (x, y) not in charged:
            i, j, choice = x, y, 2
        else:
            r, c, left, right = arms()
            if not external:
                left, right = r, c
            choice = tie if left == right else int(left > right)
            i, j = (x, a[x]) if choice == 0 else (b[y], y)
        _check(a[i] == j and b[j] == i, "disordered partner")
        if observe is not None:
            observe(i, j)
        a[i] += 1
        b[j] += 1
        if choice == 0:
            first += p.columns[j][i]-(p.columns[j][i-1] if i else 0)
        elif choice == 1:
            second += p.rows[i][j]-(p.rows[i][j-1] if j else 0)
        growth = p.price(i, j)
        price += growth
        delta = max(delta, growth)
        peak = max(peak, price+(scratch.get((i, j), 0) if scratch else 0))
        charged[i, j] = choice

        rr, cc, _, _ = arms()
        if monotone and external and choice != 2:
            paid = rr+p.rows[x][y] if choice == 0 else cc+p.columns[y][x]
            _check(paid+u[x][y] <= opt, "external dominance")
        s["both_extended"] += int(a[x] > y+1 and b[y] > x+1)
        done_x, done_y = a[x] == n, b[y] == m
        if done_x:
            price -= p.rows[x][-1]-p.retained_rows[x]
            first += p.retained_rows[x]
            if x+1 < m and a[x+1]:
                second -= p.rows[x+1][a[x+1]-1]
        if done_y:
            price -= p.columns[y][-1]-p.retained_columns[y]
            second += p.retained_columns[y]
            if y+1 < n and b[y+1]:
                first -= p.columns[y+1][b[y+1]-1]
        if done_x or done_y:
            charged[x, y] = int(not done_x)
            x, y = x+done_x, y+done_y
            s["promotions"] += 1
            if (x, y) in charged:
                s["promoted_served"] += 1
                r2, c2, _, _ = arms()
                if monotone:
                    _check(c2 <= cc if done_x else r2 <= rr, "other arm increased")

    _check(price == sum(p.retained_rows)+sum(p.retained_columns)+sum(map(sum, u)),
           "final retained storage")
    if monotone:
        overhead = max(scratch.values()) if scratch else 0
        _check(delta <= opt and peak <= 2*opt+(0 if external else delta)+overhead,
               "peak bound")
    return dict(s, peak=peak, opt=opt, delta=delta)
