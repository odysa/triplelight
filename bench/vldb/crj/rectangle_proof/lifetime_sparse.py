"""Sparse ordered cells, with optional virtual retirement of shadow endpoints."""
from collections import Counter
from functools import lru_cache

from .lifetime_balance import Problem, replay
from .lifetime_sparse_terminals import check as exact_pending


class Demand:
    """Distinct requested positions in each nonempty row and column."""
    def __init__(self, m, n, edges):
        self.rows = [[] for _ in range(m)]
        self.cols = [[] for _ in range(n)]
        for i, j in edges:
            self.rows[i].append(j)
            self.cols[j].append(i)
        for axis in (self.rows, self.cols):
            for line in axis:
                if not line or any(a >= b for a, b in zip(line, line[1:])):
                    raise ValueError("need nonempty sorted distinct partner lists")

    @staticmethod
    def exposed(axis):
        """An unconsumed terminal has no outgoing path to a later endpoint yet."""
        frontier = set()
        bad = []
        for i, neighbors in enumerate(axis):
            for j in neighbors:
                frontier.discard(j)
            if frontier:
                bad.append(i)
            frontier.add(neighbors[-1])
        return bad

    def positions(self):
        for i, line in enumerate(self.rows):
            for j in line:
                yield i, j


class Profile:
    """Only the verifier reads the complete table, never the decision rule."""
    def __init__(self, demand, steps, rest):
        self.support = demand
        self.steps, self.rest = steps, rest
        self.fees = ([0]*len(demand.rows), [0]*len(demand.cols))
        self.ends = Counter()
        for (i, j), (x, y) in steps.items():
            self.fees[0][i] += x
            self.fees[1][j] += y
        for d, axis in enumerate((demand.rows, demand.cols)):
            for k, line in enumerate(axis):
                cell = (line[-1], k) if d else (k, line[-1])
                self.ends[cell] += self.fees[d][k]-rest[d][k]

    def risk(self):
        return sum(self.fees[d][k]-self.rest[d][k]
                   for d, axis in enumerate((self.support.rows, self.support.cols))
                   for k in self.support.exposed(axis))

    def pay(self, i, j):
        a = j == self.support.rows[i][-1]
        b = i == self.support.cols[j][-1]
        ar = self.rest[0][i] if a else 0
        br = self.rest[1][j] if b else 0
        return (*self.steps[i, j], ar, br, self.fees[0][i]-ar if a else 0,
                self.fees[1][j]-br if b else 0)

    def clipped(self):
        """Offline price of the transformed instance, independently of decisions."""
        steps = {p: list(entry) for p, entry in self.steps.items()}
        removed = Counter()
        d = self.support
        for side, axis in enumerate((d.rows, d.cols)):
            for k in d.exposed(axis):
                last = axis[k][-1]
                p = (k, last) if side == 0 else (last, k)
                pay = min(steps[p][side], self.fees[side][k]-self.rest[side][k])
                steps[p][side] -= pay
                removed[p] += pay
        return Profile(self.support, steps, self.rest), max(removed.values(), default=0)

    def lifted(self):
        m, n = map(len, self.fees)
        a, b = [[0]*n for _ in range(m)], [[0]*m for _ in range(n)]
        for i in range(m):
            for j in range(n):
                x, y = self.steps.get((i, j), (0, 0))
                a[i][j] = x+(a[i][j-1] if j else 0)
                b[j][i] = y+(b[j][i-1] if i else 0)
        return Problem(a, b, *self.rest, ((0,)*n,)*m)

    def oracle(self):
        """Every admissible order in the true sparse precedence graph."""
        steps = []
        previous = {}
        for i, j in self.support.positions():
            need = previous.get((0, i), 0) | previous.get((1, j), 0)
            bit = 1 << len(steps)
            previous[0, i] = previous[1, j] = bit
            steps.append((bit, need, sum(self.steps[i, j]), self.ends[i, j]))

        @lru_cache(None)
        def best(served, live):
            vals = []
            for bit, need, cost, refund in steps:
                if not served & bit and not need & ~served:
                    charged = live+cost
                    vals.append(max(charged, best(served | bit, charged-refund)))
            return min(vals, default=0)

        result = best(0, 0)
        best.cache_clear()
        return result


def order(support, tie=0, audit=None, score=None):
    """Return only real cells. Observe deltas and terminal residues after commit."""
    rows, cols = support.rows, support.cols
    m, n = len(rows), len(cols)
    a, b = [0]*m, [0]*n
    ar, br = [0]*m, [0]*n
    u, v = [0]*m, [0]*n
    x = y = r = c = 0
    left = right = paid = peak = 0
    stats = Counter()
    while x < m and y < n:
        if r == y:
            # Empty corner. Each promotion resets at most one corner.
            i, j = x, y
            r, c = y+1, x+1
            stats["corners"] += 1
        elif _extend_row(left-right, a[-1], b[-1], score, tie):
            i = x
            j = rows[x][u[x]] if u[x] < len(rows[x]) else n-1
            if j < r:
                raise ArithmeticError("backward row arm")
            stats["jumped"] += j-r
            r = j+1
        else:
            j = y
            i = cols[y][v[y]] if v[y] < len(cols[y]) else m-1
            if i < c:
                raise ArithmeticError("backward column arm")
            stats["jumped"] += i-c
            c = i+1

        if u[i] < len(rows[i]) and rows[i][u[i]] == j:
            if v[j] == len(cols[j]) or cols[j][v[j]] != i:
                raise ArithmeticError("column order changed")
            u[i] += 1
            v[j] += 1
            da, db, ar[i], br[j] = yield i, j
            a[i] += da
            b[j] += db
            if i > x:
                right += da
            if j > y:
                left += db
            paid += da+db
            peak = max(peak, paid)
            stats["real"] += 1
            if audit:
                audit(x, y, a[x], b[y], left, right, paid)
        else:
            stats["unrequested"] += 1
        if r == n and c == m:
            break
        if r == n:
            paid -= a[x]-ar[x]
            left += ar[x]
            x += 1
            right -= a[x]
            r = y+int(c > x)
        elif c == m:
            paid -= b[y]-br[y]
            right += br[y]
            y += 1
            left -= b[y]
            c = x+int(r > y)
    stats["shadow_peak"] = peak
    return stats


def _extend_row(difference, final_row, final_column, score, tie):
    value = difference if score is None else score(difference, final_row, final_column)
    return value < 0 or value == 0 and tie == 0


def run(support, pay, tie, *, clip=False, bypass=None, audit=None, score=None):
    """Demand-only exchange. A real payment can discard a terminal immediately."""
    m, n = len(support.rows), len(support.cols)
    if clip and bypass is not None:
        raise ValueError("one shadow transformation per replay")
    program = order(support, tie, audit, score)
    i, j = next(program)
    paid = peak = extra = bypassed = 0
    bad = (set(support.exposed(support.rows)), set(support.exposed(support.cols))) if clip else ((), ())
    while True:
        da, db, r, c, ra, rb = pay(i, j)
        paid += da+db
        peak = max(peak, paid)
        paid -= ra+rb
        original = da+db
        if i in bad[0]:
            da -= min(da, ra)
        if j in bad[1]:
            db -= min(db, rb)
        if bypass == (0, i):
            bypassed += da
            da = r = 0
        if bypass == (1, j):
            bypassed += db
            db = c = 0
        extra = max(extra, original-da-db)
        try:
            i, j = program.send((da, db, r, c))
        except StopIteration as done:
            s = done.value
            if bypass is not None:
                extra = bypassed
            if (peak > s["shadow_peak"]+extra or s["real"] != sum(map(len, support.rows))
                    or s["real"]+s["unrequested"]+s["jumped"] != m*n
                    or s["unrequested"] > 2*(m+n-1)):
                raise ArithmeticError("skipped a payment or walked too many holes")
            s["actual"] = peak
            s["extra"] = extra
            return s


def verify(profile):
    """Cross-check both tie directions and arbitrary versus padded offline prices."""
    support = profile.support
    paid = profile.oracle()
    stats = Counter(cases=1, raw_opt=paid)
    for clip in (False, True):
        p, extra = profile.clipped() if clip else (profile, 0)
        lifted = p.lifted()
        padded = lifted.exact()
        risk = p.risk()
        pending = exact_pending(p)
        optimum = p.oracle() if clip else paid
        if not optimum <= padded <= optimum+pending or optimum > paid:
            raise ArithmeticError(("sparse transfer", paid, padded, risk))
        prefix = "clip_" if clip else ""
        s = Counter(padded_opt=padded, risk=risk, pending=pending,
                    strict=int(optimum < padded), refined=int(pending < risk),
                    tight_pending=int(0 < pending == padded-optimum),
                    exact_bound=int(0 < risk == padded-optimum))
        for tie in (0, 1):
            trace = []

            def pay(i, j):
                trace.append((i, j))
                return profile.pay(i, j)

            account = run(support, pay, tie, clip=clip)
            dense = []
            result = replay(lifted, padded, tie=tie, observe=lambda i, j: dense.append((i, j)))
            if (result["peak"] != account["shadow_peak"] or account["extra"] != extra
                    or trace != [cell for cell in dense if cell in profile.steps]):
                raise ArithmeticError("sparse replay differs from padded order")
            s.update(account)
            s["worse"] += int(account["actual"] > 2*paid)
        stats.update({prefix+k: v for k, v in s.items()})
    return stats
