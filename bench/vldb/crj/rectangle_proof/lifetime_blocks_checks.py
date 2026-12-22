"""Cross-check the two-corner formula against physical and general sparse pricing."""
from collections import Counter
from itertools import product
import json
from random import Random

from .lifetime_blocks import frame, order, peak
from .lifetime_chains_checks import _need
from .lifetime_scattered import Scattered
from .lifetime_shared import Allocation


def _fees(n, g, c, d):
    for i in range(n):
        first = 0 if i >= g else g
        yield Allocation(c, 0, ((i, first),), (i,))
        yield Allocation(c, 0, ((first, i),), (), (i,))
        j = (i+g) % n
        yield Allocation(d, 0, ((i, j),), (i,), (j,))


def _physical(n, g, c, d, partners, scheme):
    """Track every real position, independent of terminal projections."""
    rows, cols = [-1]*n, [-1]*n
    done, tickets = set(), set()
    count = live = high = 0
    for i, j in order(n, g, scheme, partners):
        _need(i > cols[j] and j > rows[i], "partner inversion")
        live += c*(int(rows[i] < 0)+int(cols[j] < 0))
        if (i+g) % n == j:
            tickets.add(i)
            live += d
        high = max(high, live)
        rows[i], cols[j] = j, i
        for s, v, x in ((0, i, j), (1, j, i)):
            if x != (n-1 if v < n-g else n-g-1):
                continue
            done.add((s, v))
            live -= c
            root = (v-g) % n if s else v
            _need(root in tickets, "unfunded joint closure")
            if (0, root) in done and (1, (root+g) % n) in done:
                tickets.remove(root)
                live -= d
        count += 1
    total = sum(1 for i in range(n) for _ in partners(0, i))
    _need(count == total and not live and not tickets and len(done) == 2*n,
          "missing cells or pending refunds")
    return high, count


def _maps(n, g, random):
    bare = frame(n, g)
    core = {(i, j) for i in range(n) for j in bare(0, i)}
    all_cells = set(product(range(n), repeat=2))
    complete = {(i, j) for i, j in all_cells if max(i, j) >= g and min(i, j) < n-g}
    options = sorted(complete-core)
    for mode in ("frame", "full", "random"):
        if (mode == "random" and len(options) <= 1) or (mode == "full" and not options):
            continue
        actual = core if mode == "frame" else complete if mode == "full" else (
            core | set(random.sample(options, len(options)//2)))
        yield mode, all_cells-actual, actual


def _small():
    random = Random(19013)
    checks = Counter()
    for g in range(1, 6):
        for gap in sorted({0, 1, 2, 3, g, 2*g, 4*g}):
            n = 2*g+gap
            for mode, holes, actual in _maps(n, g, random):
                def entries(s, v):
                    return (k for k in range(n) if ((k, v) if s else (v, k)) in actual)

                for c, d in ((1, 1), (1, 2), (2, 1), (3, 4), (4, 3), (5, 99), (2192, 5440)):
                    nominal, strategy = peak(n, g, c, d)
                    observed, count = _physical(n, g, c, d, entries, strategy)
                    exact = Scattered(n, n, holes, _fees(n, g, c, d)).prices()
                    _need(observed == nominal, "witness price")
                    _need(exact.possible(nominal) and not exact.possible(nominal-1),
                          "independent budget disagreement")
                    checks.update(cases=1, events=count)
                    checks[mode] += 1
                    checks[strategy] += 1
    return checks


def _large(n, g, c, d):
    expected, strategy = peak(n, g, c, d)
    measured, count = _physical(n, g, c, d, frame(n, g), strategy)
    _need(expected == measured and count <= 7*n-2*g, "frame scale")
    return dict(n=n, g=g, c=c, d=d, visits=count, peak=expected, rule=strategy)


if __name__ == "__main__":
    report = dict(budgets=_small(), scales=[
        _large(32768, g, c, d) for g, c, d in (
            (1, 2192, 5440), (4096, 2192, 5440), (13000, 2192, 5440),
            (16384, 2192, 5440), (4096, 5440, 2192))])
    print(json.dumps(report, sort_keys=True, indent=2))
