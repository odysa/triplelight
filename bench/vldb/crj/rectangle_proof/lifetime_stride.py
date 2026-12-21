"""Compare a projected release-order guide against any full strip path."""
from dataclasses import dataclass


def _prefix(items):
    values = [0]
    for w in items:
        values.append(values[-1]+w)
    return tuple(values)


def spacing(weights, budget):
    """Keep the latest marker at each first excess. Requires known refunds."""
    marks = []
    load = 0
    for i, w in enumerate(weights, 1):
        if load+w > budget:
            marks.append(i)
            load = 0
        else:
            load += w
    return tuple(marks)


def _largest_run(weights, marks):
    best = load = 0
    for i, w in enumerate(weights, 1):
        load = 0 if i in marks else load+w
        best = max(best, load)
    return best


def project(path, rs, cs):
    """Marker positions in this module count releases from one."""
    x = y = 0
    word = []
    for letter in path:
        if letter == "R":
            x += 1
            if x in rs:
                word.append(letter)
        else:
            y += 1
            if y in cs:
                word.append(letter)
    return "".join(word)


def decode(m, n, rs, cs, word, *, tail):
    x = y = 0
    rows, cols = iter(rs), iter(cs)
    result = []
    for letter in word:
        if letter == "R":
            marker = next(rows)
            result.append("R"*(marker-x))
            x = marker
        else:
            marker = next(cols)
            result.append("C"*(marker-y))
            y = marker
    a, b = "R"*(m-1-x), "C"*(n-1-y)
    result.append(a+b if tail == "R" else b+a)
    return "".join(result)


def by_refund(m, n, budget, word, *, tail):
    """Commit one full strip before receiving its endpoint's actual refund."""
    remaining = {"R": m-1, "C": n-1}
    for side in word:
        spent = 0
        while remaining[side]:
            refund = yield side
            spent += refund
            remaining[side] -= 1
            if spent > budget:
                break
    for side in (tail, "C" if tail == "R" else "R"):
        for _ in range(remaining[side]):
            yield side


@dataclass(frozen=True)
class Strip:
    """Exact cumulative acquisitions and endpoint release prices."""
    costs: tuple
    rows: tuple
    columns: tuple

    @classmethod
    def price(cls, p):
        m, n = len(p.rows), len(p.columns)
        total = 0
        sums = []
        for i in range(m):
            fees = _prefix(p.price(i, j) for j in range(n))
            total += fees[n]
            sums.append(fees)
        # Union of i leading rows and j leading columns. Move from
        # an empty row strip to each larger one, avoiding overlap.
        prefix = [sum(row[j] for row in sums) for j in range(n)]
        costs = [tuple(prefix)]
        for i in range(m-1):
            prefix = [v+sums[i][n]-sums[i][j] for j, v in enumerate(prefix)]
            costs.append(tuple(prefix))
        rows = tuple(p.rows[i][-1]-p.retained_rows[i] for i in range(m-1))
        cols = tuple(p.columns[j][-1]-p.retained_columns[j] for j in range(n-1))
        return cls(tuple(costs), rows, cols), total

    def path(self, word, total):
        """Actual pre-refund charges with separate final joint cell."""
        x = y = returned = 0
        paid = []
        for letter in word:
            if letter == "R":
                refund = self.rows[x]
                x += 1
            else:
                refund = self.columns[y]
                y += 1
            paid.append((x, y, self.costs[x][y]-returned))
            returned += refund
        if x != len(self.rows) or y != len(self.columns):
            raise ValueError("incomplete release order")
        return paid, total-returned

    def check(self, guide, total, rs, cs, *, tail, stats, restored=None):
        original, last = self.path(guide, total)
        decoded = restored if restored is not None else decode(
            len(self.rows)+1, len(self.columns)+1, rs, cs, project(guide, rs, cs), tail=tail)
        trial, end = self.path(decoded, total)
        if end != last:
            raise ArithmeticError("final joint charge changed")
        budget = max(_largest_run(self.rows, rs), _largest_run(self.columns, cs))
        k = 0
        previous = 0
        for i, j, cost in trial:
            while original[k][0] < i or original[k][1] < j:
                k += 1
            x, y, reference = original[k]
            if i == previous+1:
                same, positions = x == i and guide[k] == "R", (i, x, rs, self.rows)
                if same:
                    positions = j+1, y, cs, self.columns
            else:
                same, positions = y == j and guide[k] == "C", (j, y, cs, self.columns)
                if same:
                    positions = i+1, x, rs, self.rows
            previous = i
            start, stop, marked, refunds = positions
            if any(start <= p <= stop for p in marked):
                raise ArithmeticError(("marker inversion", guide, decoded, i, j))
            excess = sum(refunds[start-1:stop])
            if cost > reference+excess or excess > budget:
                raise ArithmeticError(("unpaid release", cost, reference, excess, budget))
            stats["local"] += 1
            stats["opposite"] += int(not same)
            stats["cross_positive"] += int(not same and cost > reference)
        first = max([last, *(r[2] for r in original)])
        after = max([end, *(r[2] for r in trial)])
        if after > first+budget:
            raise ArithmeticError("path bound")
        stats["checks"] += 1
        stats["more"] += int(after > first)
        stats["less"] += int(after < first)
        stats["tight"] += int(0 < budget == after-first)
        return first, after, budget
