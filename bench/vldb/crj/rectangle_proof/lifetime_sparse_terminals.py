"""Independent all-prefix and terminal-predecessor prices for sparse support."""
from itertools import product


def _terminals(d):
    m = len(d.rows)
    n = len(d.cols)
    previous = [0]*n
    prec = [0]*(m+n)
    for i, row in enumerate(d.rows):
        past = 0
        for j in row:
            past |= previous[j]
            if j == row[-1]:
                past |= 1 << i
            if i == d.cols[j][-1]:
                past |= 1 << (j+m)
            previous[j] = past
            if j == row[-1]:
                prec[i] = past
            if i == d.cols[j][-1]:
                prec[m+j] = past
    return prec


def exact(profile):
    """Remove descendants of each possible pair of unfinished terminal cells."""
    d = profile.support
    m, n = len(d.rows), len(d.cols)
    price = [x-y for charges, rest in zip(profile.fees, profile.rest, strict=True)
             for x, y in zip(charges, rest, strict=True)]
    masks = _terminals(d)
    answer = 0
    for x, y in product(range(m), range(m, m+n)):
        missing = (1 << x) | (1 << y)
        ans = sum(cost for k, (p, cost) in enumerate(zip(masks, price, strict=True))
                  if (x < k < m or y < k) and not p & missing)
        answer = max(answer, ans)
    return answer


def enumerated(profile):
    """Explore all legal prefix sets without using a path-closure computation."""
    rows, cols = profile.support.rows, profile.support.cols
    a = [0]*len(rows)
    b = [0]*len(cols)
    visited = set()

    def visit():
        state = tuple(a)
        if state in visited:
            return 0
        visited.add(state)
        cost = 0
        for side, (pos, lines) in enumerate(((a, rows), (b, cols))):
            gap = False
            for t, (k, line) in enumerate(zip(pos, lines, strict=True)):
                if k != len(line):
                    gap = True
                elif gap:
                    cost += profile.fees[side][t]-profile.rest[side][t]
        for i, k in enumerate(a):
            if k != len(rows[i]):
                j = rows[i][k]
                if cols[j][b[j]] == i:
                    a[i] += 1
                    b[j] += 1
                    cost = max(cost, visit())
                    a[i] -= 1
                    b[j] -= 1
        return cost

    return visit()


def check(profile):
    loose = profile.risk()
    maximum = exact(profile)
    if maximum > loose or maximum != enumerated(profile):
        raise ArithmeticError("terminal predecessor width")
    return maximum
