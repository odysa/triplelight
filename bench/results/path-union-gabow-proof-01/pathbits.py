"""Candidate-rank model of G. Inputs are immutable compiled arms in list order.

The Python data structures are logical stand-ins. Only the explicit byte formulas
model search reservations on a 64-bit target.
"""

from bisect import bisect_left
from dataclasses import dataclass

MAX_RANKS = (1 << 31) - 3
SELF = 1 << 31
NIL = (1 << 32) - 1
PAGE = 512
HEADER = 24  # Bytes for a three-word vector header on the modeled 64-bit target.


def widths(n):
    while n:
        n = (n + 63) // 64
        yield n
        if n == 1:
            break


def bitmap_bytes(n):
    return 8 * sum(widths(n))


def search_bytes(n, capacity, allocated=None):
    if allocated is None:
        allocated = capacity
    assert 0 <= allocated <= capacity <= n
    return (
        2 * bitmap_bytes(n)
        + 4 * ((n + 63) // 64)
        + 2 * bitmap_bytes(capacity)
        + HEADER * ((capacity + PAGE - 1) // PAGE)
        + 8 * allocated
    )


def admit(n, room):
    """Maximum affordable active capacity under the model's fixed layout."""
    if not 0 <= n <= MAX_RANKS or room < search_bytes(n, int(n != 0)):
        return None
    lo, hi = int(n != 0), n
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if search_bytes(n, mid) <= room:
            lo = mid
        else:
            hi = mid - 1
    return lo


def low_bit(word):
    assert word
    return (word & -word).bit_length() - 1


class Bits:
    """Successor dictionary with one summary bit for each nonempty word."""

    def __init__(self, n, full=False):
        self.n = n
        self.levels = []
        bits = n
        for size in widths(n):
            row = [0] * size
            if full:
                row = [(1 << 64) - 1] * size
                row[-1] >>= 64 * size - bits
            self.levels.append(row)
            bits = size

    def __contains__(self, i):
        return bool(self.levels[0][i // 64] & (1 << (i % 64)))

    def put(self, i, value):
        assert 0 <= i < self.n
        for row in self.levels:
            i, bit = divmod(i, 64)
            old = row[i]
            mask = 1 << bit
            row[i] = old | mask if value else old & ~mask
            if bool(old) == bool(row[i]):
                break

    def next(self, i):
        for level, row in enumerate(self.levels):
            j, bit = divmod(i, 64)
            if j >= len(row):
                break
            tail = row[j] >> bit
            if tail:
                i += low_bit(tail)
                while level:
                    level -= 1
                    i = 64 * i + low_bit(self.levels[level][i])
                return i
            i = j + 1
        return self.n


class Stack:
    """Push strictly increasing slot indices. Empty top is -1."""

    def __init__(self, capacity):
        self.bits = Bits(capacity)
        self.first = capacity
        self.size = 0

    def top(self):
        return self.bits.n - 1 - self.first

    def push(self, i):
        assert self.top() < i < self.bits.n
        self.first = self.bits.n - 1 - i
        self.bits.put(self.first, True)
        self.size += 1

    def pop(self):
        i = self.top()
        assert i >= 0
        self.bits.put(self.first, False)
        self.size -= 1
        self.first = self.bits.next(self.first + 1) if self.size else self.bits.n
        return i

    def snapshot(self):
        return tuple(i for i in range(self.bits.n) if self.bits.n - 1 - i in self.bits)


def candidates(arms):
    subjects = {x for arm in arms for x, adj in arm.items() if adj}
    objects = {y for arm in arms for adj in arm.values() for y in adj}
    return sorted(subjects & objects)


def intersect(ids, arms, x, start, root, fresh, trace, poll):
    """Same co-seek contract for both traversals. Record actual arm count."""
    i = start
    while i < len(ids):
        if fresh is not None and i > root:
            i = fresh.next(i)
            if i == len(ids):
                break
        bound = ids[i]
        y = None
        for count, arm in enumerate(arms, 1):
            poll("seek")
            row = arm.get(ids[x], ())
            pos = bisect_left(row, bound)
            if pos != len(row):
                hit = row[pos]
                if y is None or hit < y:
                    y = hit
                if y == bound:
                    break
        if trace is not None:
            trace.append((ids[x], bound, y, count))
        if y is None:
            break
        i = bisect_left(ids, y, i)
        if i < len(ids) and ids[i] == y:
            return i
    return None


@dataclass
class Meter:
    """Abstract search and output budget, excluding IDs and storage cursors."""

    limit: int = 1 << 60
    held: int = 0
    peak: int = 0
    high: int = 0
    closed: int = 0
    depth: int = 0
    bucket: int = 0
    capacity: int = 0
    allocated: int = 0

    def reserve(self, size):
        if size > self.limit:
            return False
        self.held = size
        self.peak = max(self.peak, size)
        return True


def ignore(_):
    pass


def decide(ids, arms, cap, meter, poll, trace, observe, fault):
    n = len(ids)
    fresh = Bits(n, True)
    possible = Bits(n, True)
    path, roots = Stack(cap), Stack(cap)
    head = [NIL] * ((n + 63) // 64)
    active, prev = [], []
    meter.allocated = min(cap, PAGE)

    def open_rank(x):
        poll("open")
        slot = len(active)
        if slot == cap:
            return False
        if slot == meter.allocated:
            poll("grow")
            allocated = min(meter.allocated + PAGE, cap)
            if not meter.reserve(search_bytes(n, cap, allocated)):
                return False
            meter.allocated = allocated
        assert x in fresh
        fresh.put(x, False)
        prev.append(head[x // 64])
        head[x // 64] = slot
        active.append(x)
        path.push(slot)
        roots.push(slot)
        meter.high = max(meter.high, slot + 1)
        meter.depth = max(meter.depth, path.size)
        if observe:
            observe(active, path, roots)
        return True

    def position(x):
        p = head[x // 64]
        steps = 0
        while p != NIL:
            steps += 1
            assert steps <= 64
            meter.bucket = max(meter.bucket, steps)
            if active[p] & ~SELF == x:
                return p
            p = prev[p]
        return None

    root = fresh.next(0)
    while root < n:
        if not open_rank(root):
            return None
        start = root
        while (slot := path.top()) >= 0:
            poll("visit")
            x = active[slot] & ~SELF
            skipping = roots.top() == 0
            if fault == "skip-root" and skipping:
                start = max(start, root + 1)
            y = intersect(
                ids, arms, x, start, root, fresh if skipping else None, trace, poll
            )
            if y is not None:
                start = y + 1
                if y in fresh:
                    if not open_rank(y):
                        return None
                    start = root
                elif y == x:
                    active[slot] |= SELF
                elif not skipping and (p := position(y)) is not None:
                    if fault == "path-only" and p not in path.snapshot():
                        continue
                    while roots.top() > p:
                        poll("merge")
                        roots.pop()
                continue

            path.pop()
            if roots.top() == slot:
                roots.pop()
                if len(active) == slot + 1 and not active[slot] & SELF:
                    possible.put(x, False)
                while len(active) > slot:
                    poll("close")
                    rank = active.pop() & ~SELF
                    assert head[rank // 64] == len(active)
                    head[rank // 64] = prev.pop()
                    meter.closed += 1
            start = (slot if fault == "slot-resume" else x) + 1
        assert not active and roots.top() == -1 and not prev
        root = fresh.next(root + 1)
    assert fresh.next(0) == n and all(p == NIL for p in head)
    return possible


def run(
    arms,
    *,
    meter=None,
    trace=None,
    observe=None,
    poll=ignore,
    commit=ignore,
    row_bytes=32,
    fault=None,
):
    """Return (rank-ordered survivors, emission order), or refuse without publication."""
    if meter is None:
        meter = Meter()
    assert not meter.held and row_bytes >= 0
    ids = candidates(arms)
    n = len(ids)
    cap = admit(n, meter.limit)
    if cap is None:
        return None
    meter.capacity = cap
    try:
        if not meter.reserve(search_bytes(n, cap, min(cap, PAGE))):
            return None
        poll("reserved")
        possible = decide(ids, arms, cap, meter, poll, trace, observe, fault)
        if possible is None:
            return None
        if not meter.reserve(bitmap_bytes(n)):
            return None
        poll("selected")
        survivors = tuple(value for i, value in enumerate(ids) if i in possible)
        if not meter.reserve(bitmap_bytes(n) + len(survivors) * row_bytes):
            return None
        rows = []
        for index, arm in enumerate(arms):
            i = possible.next(0)
            while i != n:
                poll("row")
                if index + 1 == len(arms) or arm.get(ids[i]):
                    rows.append(ids[i])
                    possible.put(i, False)
                i = possible.next(i + 1)
        assert len(rows) == len(survivors) and possible.next(0) == n
        poll("finish")
        answer = (survivors, tuple(rows))
        commit(answer)
        return answer
    finally:
        meter.held = 0
