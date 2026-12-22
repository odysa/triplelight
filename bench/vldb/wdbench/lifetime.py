"""Prices for non-overlapping compressed-frame lifetimes under owner contention."""
from bisect import bisect_left, bisect_right
from collections import Counter
from functools import lru_cache

from audit_pack import require
from frame_cache import overlap
from source_budget import CONTROL, calls
from source_fences import MASK_HEADER, NET_POOL


LIMIT = 234717
GRID = (0, *(k << 10 for k in (4, 8, 16, 24, 32, 64, 128, 192)), LIMIT)
MODES = ("whole", "next", "actual", "epoch", "prepaid", "outer")
WIDTH = 1024
MAX_CUTS = 2_000_000


def steps(price, ceiling):
    """Location and size of every jump in a nondecreasing integer grouping count."""
    def split(a, b, x, y):
        require(x <= y, "nonmonotone grouping")
        if x == y:
            return
        if a+1 == b:
            yield b, y-x
            return
        mid = (a+b)//2
        z = price(mid)
        yield from split(a, mid, x, z)
        yield from split(mid, b, z, y)
    base = price(0)
    return [(0, base), *split(0, ceiling, base, price(ceiling))]


def curve(parts):
    events = Counter()
    for part in parts:
        for start, count in part:
            events[start] += count
    require(0 in events, "empty exposure")
    starts = sorted(events)
    total = []
    for x in starts:
        total.append((total[-1] if total else 0)+events[x])
    return lambda grant: total[bisect_right(starts, grant)-1]


def edge_choices(axis, span, ceiling, header):
    """Every proper prefix and suffix and at most one copy of the full interval."""
    first, end = span
    budget = ceiling-header
    last = bisect_right(axis, axis[first]+budget, first+1, end+1)
    for j in range(first+1, last):
        yield first, j
    earliest = bisect_left(axis, axis[end]-budget, first+1, end)
    for i in range(earliest, end):
        yield i, end


def interval_pairs(requests):
    """Use anonymous ranks only among requests that could participate in a lifetime."""
    groups = {}
    for i, req in enumerate(requests):
        groups.setdefault(req.plan.origin, []).append(i)
    chains = [k for k in groups.values() if len(k) > 1]
    slots = {n: i for i, n in enumerate(sorted(n for k in chains for n in k))}
    for chain in chains:
        for i, x in enumerate(chain):
            for j in range(i+1, len(chain)):
                y = chain[j]
                yield slots[x], slots[y], chain[i:j+1]


class Reader:
    def __init__(self, axis, requests, ceiling, guaranteed):
        self.axis = axis
        self.rows, self.prices = [], []
        for req in requests:
            event = req.hit(ceiling, False, guaranteed)
            nominal = req.plan.high if guaranteed else req.plan.low
            balance = NET_POOL-nominal.fixed if nominal.adjustable else CONTROL+ceiling
            require(event.cap == min(CONTROL, balance-ceiling), "credit changed")
            self.rows.append((event.demand, event.visible, balance))
            self.prices.append(steps(lambda q: calls(axis, event.demand, min(balance-q, CONTROL)), ceiling))
        self.total = curve(self.prices)

        @lru_cache(maxsize=4096)
        def groups(span, cap):
            """A cut removes a middle run. Group each uncovered side from its outer end."""
            lo, hi = span
            start, end = lo, hi
            left, right = [], []
            while start < hi:
                left.append(start)
                start = bisect_right(axis, axis[start]+cap, start+1, hi+1)-1
                require(start > left[-1], "undersized prefix cap")
            while end > lo:
                right.append(end)
                end = bisect_left(axis, axis[end]-cap, lo, end)
                require(end < right[-1], "undersized suffix cap")
            require(len(left) == len(right), "unequal group counts")
            return left, list(reversed(right))
        self.groups = groups

        @lru_cache(maxsize=65536)
        def residual(span, balance, clip, q):
            a, b = span
            left, right = clip
            cap = min(CONTROL, balance-q)
            return calls(axis, (a, min(b, left)), cap) + calls(axis, (max(a, right), b), cap)
        self.residual = residual

    def at(self, positions):
        """Separate affected later hits from cold and unrelated work in the same lifetime."""
        later = set(positions[1:])
        miss = curve(self.prices[i] for i in range(positions[0], positions[-1]+1) if i not in later)
        direct = curve(self.prices[i] for i in later)
        repeated = Counter(self.rows[i] for i in later)
        return miss, direct, tuple(repeated.items())


class Offers:
    """Keep the best positive-volume gain at each call count plus pure call reductions."""
    def __init__(self):
        self.rows = {}

    def offer(self, delta, saved, paid):
        if saved <= 0 and delta >= 0:
            return
        old = self.rows.get(delta)
        if old is None or (saved, -paid) > old:
            self.rows[delta] = (saved, -paid)

    def sorted(self):
        results = []
        for delta, (saved, paid) in sorted(self.rows.items()):
            if not results or saved > results[-1][1]:
                results.append((delta, saved, -paid))
        return results


def actual_options(reader, span, positions, grid, header, output, allowance):
    miss, direct, hits = reader.at(positions)
    charge = miss(0)+direct(0)
    paid = [direct(q) for q in grid]
    extra = [miss(q)-charge for q in grid]
    tested = 0
    for clip in edge_choices(reader.axis, span, grid[-1], header):
        tested += 1
        require(tested <= allowance, "direct enumeration cap")
        a, b = clip
        hold = header+reader.axis[b]-reader.axis[a]
        saved = sum(n*overlap(reader.axis, clip, visible) for (_, visible, _), n in hits)
        residual = sum(n*reader.residual(d, balance, clip, hold) for (d, _, balance), n in hits)
        delta = miss(hold)-charge+residual
        for k in range(bisect_left(grid, hold), len(grid)):
            q, cell = grid[k], output[k]
            cell["actual"].offer(delta, saved, hold)
            if len(positions) == 2:
                cell["next"].offer(delta, saved, hold)
            if clip == span:
                cell["whole"].offer(delta, saved, hold)
            remaining = 0
            for (d, _, balance), n in hits:
                starts, ends = reader.groups(d, min(CONTROL, balance-q))
                remaining += n*(bisect_left(starts, a)+len(ends)-bisect_right(ends, b))
            cell["epoch"].offer(extra[k]+remaining, saved, q)
            cell["prepaid"].offer(remaining-paid[k], saved, q)
    return tested


def relaxed_options(reader, span, positions, grid, header, output, width):
    """Relax a common resident interval to independently chosen bytes on each hit."""
    miss, direct, later = reader.at(positions)
    charge = miss(0)+direct(0)
    axis = reader.axis
    duration = axis[span[1]]-axis[span[0]]
    # Each grid boundary terminates a bin. A partial final bin is allowed.
    stops = sorted(set(grid[1:]) | set(range(width, grid[-1], width)))
    lower = header+1
    for high in stops:
        if high < lower or lower-header > duration:
            continue
        maximum = min(high-header, duration)
        delta = miss(lower)-charge
        saved = 0
        for (core, outer, balance), n in later:
            saved += n*min(maximum, overlap(axis, span, outer))
            cap = min(CONTROL, balance-lower)
            mandatory = axis[core[1]]-axis[core[0]]-min(maximum, overlap(axis, span, core))
            uncovered = reader.residual(core, balance, span, lower)
            delta += n*max(uncovered, (mandatory+cap-1)//cap)
        for k in range(bisect_left(grid, high), len(grid)):
            output[k]["outer"].offer(delta, saved, high)
        lower = high+1


def options(axis, requests, grid=GRID, header=MASK_HEADER, width=WIDTH):
    require(0 == grid[0] < grid[-1] and list(grid) == sorted(set(grid)), "invalid ceilings")
    worst, best = [Reader(axis, requests, grid[-1], v) for v in (True, False)]
    require(worst.total(0) == best.total(0), "uncertain base")
    cells = [{key: [] for key in MODES} for _ in grid]
    tested = pairs = 0
    for start, stop, sequence in interval_pairs(requests):
        span = requests[sequence[0]].core
        current = [{kind: Offers() for kind in MODES} for _ in grid]
        tested += actual_options(worst, span, sequence, grid, header, current, MAX_CUTS-tested)
        relaxed_options(best, span, sequence, grid, header, current, width)
        for records, cell in zip(current, cells):
            for name, offers in records.items():
                cell[name].append((start, stop, offers.sorted()))
        pairs += 1
    return dict(fragments=tested, pairs=pairs, empty=[worst.total(q) for q in grid], cells=cells)
