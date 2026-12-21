"""Generate the fixed negative-demand stream of sweep.md and audit its costs."""

from itertools import chain
from pathlib import Path


def require(condition, message):
    if not condition:
        raise ArithmeticError(message)


def _rotations(n):
    """Inclusive endpoints for the two rotations of each complete cycle."""
    for start in range(0, n, 2):
        yield start, n - 1, n + 1, n - 1, n + 1
        for x in range(n - 1, 2, -1):
            yield start, x - 1, x + 1, x - 1, x
        yield start, 1, 3, 0, 2
        yield start, 0, 2, 1, n + 2


def _base(n):
    m = 2 * n + 1
    for t in range(m):
        for s in range(t, m):
            yield s, t

    # After setup the next sweep increases the reverse cutoff.
    # Pair source B with target A at each position, reusing one root
    # inside the indicated interval. Rotate its IDs after that pass.
    a = list(reversed(range(m)))
    b = a.copy()
    for start, i, j, q, r in _rotations(n):
        i, j, q, r = (start + x for x in (i, j, q, r))
        for p in range(m):
            yield b[p], a[i if i <= p <= j else p]
        a[i:j + 1] = a[i + 1:j + 1] + [a[i]]
        for p in reversed(range(m)):
            yield b[r if q <= p <= r else p], a[p]
        b[q:r + 1] = [b[r]] + b[q:r]


def _replicate(stream, n, copies):
    if n < 4 or n % 2 or copies < 1 or (copies - 1) % (2 * n + 3):
        raise ValueError("need even n >= 4 and copies = 1 + L(2n + 3) for L >= 0")
    for s, t in stream:
        for c in range(copies):
            yield copies * s + c, copies * t + c


def rows(n, copies=1):
    """Setup followed by n squared sweeps. Roles have disjoint IDs."""
    yield from _replicate(_base(n), n, copies)


def certification_tail(n, copies=1):
    """Extend the matching to the cost of the explicit offline schedule."""
    m = 2 * n + 1
    fresh_targets = ((i, m + i) for i in range(n))
    fresh_sources = ((m + i, n + 1 + i) for i in range(n))
    yield from _replicate(chain(fresh_targets, fresh_sources), n, copies)


def optimum(stream, n, copies, h):
    """Check every request against the schedule and extract a disjoint matching."""
    m = 2 * n + 1
    setup = copies * m * (m + 1) // 2
    tail = len(stream) - 2 * n * copies
    sources = {(0, s) for s in range(n * copies)}
    targets = {(1, t) for t in range((n + 1) * copies, m * copies)}
    # In setup, retain the current group of reverse IDs. Discard old
    # groups until the last n. Then add the n forward groups.
    live = set()
    current = -1
    cost = 0
    matching = []
    for j, (s, t) in enumerate(stream):
        if j < setup:
            group = t // copies
            if group != current:
                require(group == current + 1, "reverse group order changed")
                if group <= n + 1:
                    live.clear()
                current = group
            if (1, t) not in live:
                live.add((1, t))
                cost += 1
            if s == t + n * copies and group <= n:
                matching.append((s, t))
        else:
            if j == setup:
                require(live == targets and cost == m * copies, "incomplete setup")
                live.update(sources)
                cost += len(sources)
            if j >= tail:
                matching.append((s, t))
        require(len(live) <= h and ((0, s) in live or (1, t) in live), "offline proof")
    require(len(matching) == cost == copies * (m + n), "witness size")
    require(all(len(set(role)) == cost for role in zip(*matching)), "matching conflict")
    return cost


def audit(n, scale):
    """Price actual cursor resizes independently of the controller's counters."""
    from bench.vldb.crj.eviction.heights import Budget, serve

    m = 2 * n + 1
    r = 1 + scale * (m + 2)
    k = r * (m + 1) - 1
    h = r * (m - 1) + 2 * scale
    budget = Budget(k, h)
    require(budget.width == m and budget.mass == m * (k + 1) - 2, "parameters")
    stream = list(rows(n, r))
    boundary = len(stream)
    tri = m * (m + 1) // 2
    require(boundary == r * (tri + n * n * m), "incorrect number of requests")
    stream.extend(certification_tail(n, r))
    exact = optimum(stream, n, r, h)
    live = set()
    purchases = 0
    peak = 0
    core = r * tri + (r - 1) * m + n * n * ((2 * r - 1) * m - 1) + int(r > 1)

    def resize(role, root, length):
        nonlocal purchases, peak
        key = role, root
        require(length in (0, 1) and length != int(key in live), "illegal cursor resize")
        if length:
            live.add(key)
            purchases += 1
            peak = max(peak, len(live))
            require(peak <= k, "online cap")
        else:
            live.remove(key)

    def test(s, t, x, y):
        require(x == int((0, s) in live) and y == int((1, t) in live), "wrong proof")
        return False if x or y else None

    def requests():
        for j, pair in enumerate(stream):
            if j == boundary:
                require(purchases == core, "core purchase formula")
            yield pair

    answers, stats = serve(requests(), k, h, test, resize)
    require(answers == [False] * len(stream) and not stats.refused, "lost answer")
    require(stats.served == len(stream) and stats.events == purchases, "charges")
    require(stats.peak == peak and purchases - stats.backtracks == len(live), "residency")
    require(core <= purchases <= budget.factor * exact, "policy bounds")
    return n, scale, k, h, len(stream), core, purchases, exact


def main():
    document = Path(__file__).with_suffix(".md").read_text(encoding="utf-8")
    cases = [(4, 0), (8, 0), (16, 0), (32, 0), (4, 1), (8, 1), (12, 1), (8, 2)]
    for n, scale in cases:
        result = audit(n, scale)
        row = "| " + " | ".join(f"{value:,}" for value in result) + " |"
        print(row)
        require(document.count(row) == 1, "table drift")


if __name__ == "__main__":
    main()
