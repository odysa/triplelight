"""A FIFO-specific retained-suffix stress test with an exact matching witness."""
from dataclasses import dataclass
from itertools import chain


BLOCKS = 8


@dataclass(frozen=True)
class Size:
    n: int

    def __post_init__(self):
        if type(self.n) is not int or self.n < 4 or self.n % 2:
            raise ValueError("expected even n >= 4")

    @property
    def m(self):
        return BLOCKS * (2 * self.n + 1) + 2

    @property
    def r(self):
        return self.m + 3

    @property
    def g(self):
        return (self.r + BLOCKS - 1) // BLOCKS

    @property
    def h(self):
        return self.r * (self.m - 1) + 2

    @property
    def k(self):
        return self.r * (self.m + 1) - 1

    @property
    def dummy(self):
        return self.r * self.m


def _intervals(n):
    for start in range(0, n, 2):
        cycles = [(n - 1, n + 1, n - 1, n + 1)]
        cycles.extend((j, j + 2, j, j + 1) for j in range(n - 2, 1, -1))
        cycles.extend(((1, 3, 0, 2), (0, 2, 1, n + 2)))
        for a, b, c, d in cycles:
            yield True, range(a + start + 1, b + start + 1)
            yield False, range(c + start, d + start)


def _triangle(size):
    """Setup groups of r forward IDs sorted by final height, low to high."""
    live = list(range(size.r * size.m))
    while live:
        if len(live) == size.r:
            yield live, live
            return
        yield live, live[-size.r - 1:-1]
        live = [live[-1], *live[:-size.r - 1]]


def _anchors(size, left, right):
    fixed = (size.r - size.g) // 2
    anchors = set(), set()
    for p in range(size.m):
        if p == 0:
            count, opposite = 0, size.r
        elif p == size.m - 1:
            count, opposite = size.r, 0
        else:
            local = (p - 1) % (2 * size.n + 1)
            count = fixed + size.g * (local < size.n)
            opposite = size.r - size.g - fixed + size.g * (local > size.n)
        anchors[0].update(left[p][:opposite])
        anchors[1].update(right[p][:count])
    return anchors


def _carry(size, ascending, changes):
    """Drop one nonanchor at plain boundaries or g in a rotation."""
    counts = [0]
    for rank in range(1, size.m - 1):
        p = rank if ascending else size.m - 1 - rank
        counts.append(size.g if (p - 1) % (2 * size.n + 1) in changes else 0)
    counts.append(0)
    if counts[1]:
        raise ArithmeticError("reusing the low boundary")
    return counts


def _exchange(raw, prior, need, last_flag, anchors, terminal):
    """Pair earlier anchor promotions with FIFO-admissible omitted raw tokens."""
    u = max(1, need)
    r = len(raw)
    lifted = [prior[-1]]
    if (lifted[0] in anchors) != (need > 0 or terminal):
        raise ArithmeticError("last copy has wrong status")
    if terminal:
        return [*lifted, *raw[:-1]], [raw[-1]], set(lifted)
    if need:
        candidates = [v for v in prior[:r - 2 * u] if v in anchors]
        lifted.extend(candidates[:u - 1])
    if len(lifted) != u:
        raise ArithmeticError("too few earlier anchors")
    dropped = [v for v in raw if v not in anchors][-u:]
    skips = set(dropped)
    last = next(v for v in reversed(raw) if v not in skips and (v in anchors) == last_flag)
    skips.add(last)
    keep = []
    for rank, v in enumerate(raw, 1):
        if v not in skips:
            keep.append(v)
            if rank > 2 * len(keep):
                raise ArithmeticError("raw token not yet evicted")
    selected = [prior[-1], *keep, *lifted[1:], last]
    if len(selected) != r or len(skips) != u + 1:
        raise ArithmeticError("wrong promotion count")
    return selected, dropped, set(lifted)


def _align(order, partners, active, other):
    yes = [v for v in partners if v in other]
    no = [v for v in partners if v not in other]
    paired = []
    for v in order:
        target = no if v in active and no else yes
        if not target:
            raise ArithmeticError("insufficient anchors")
        paired.append(target.pop())
    return paired


class Family:
    """IDs are role local. The matching spans setup and the final tail."""
    def __init__(self, n):
        self.size = size = Size(n)
        self._left = [dropped for _, dropped in _triangle(size)][::-1]
        self._right = [list(range(t * size.r, (t + 1) * size.r)) for t in reversed(range(size.m))]
        self.anchors = _anchors(size, self._left, self._right)
        self.optimum = size.m * size.r + len(self.anchors[0]) + 1
        if sum(map(len, self.anchors)) + 1 > size.h or len(self.anchors[1]) + size.r > size.h:
            raise ArithmeticError("offline schedule exceeds comparison capacity")

    def setup(self):
        size = self.size
        for t, (order, _) in enumerate(_triangle(size)):
            for i, source in enumerate(order):
                target = t * size.r + i % size.r
                yield source, target
                if i >= len(order) - size.r:
                    if i != len(order) - 1 or t == size.m - 1:
                        yield size.dummy, target
                    yield self._fresh(0, target), target

    def _fresh(self, kind, index):
        return self.size.dummy + 1 + 4 * index + kind

    def passes(self):
        size = self.size
        raw = self._right
        partners = self._left.copy()
        partners[0] = [partners[0][-1], *partners[0][:-1]]
        for sweep, (ascending, changes) in enumerate(_intervals(size.n)):
            active = self.anchors[int(ascending)]
            other = self.anchors[int(not ascending)]
            lifts = _carry(size, ascending, changes)
            next_partners, next_raw = [], []
            for rank in range(size.m):
                terminal = rank == size.m - 1
                if rank == 0:
                    # The first increment was the mandatory retry of the
                    # preceding boundary, including the setup boundary.
                    order = [raw[0][-1], *(self._fresh(1, sweep * size.r + j)
                                            for j in range(1, size.r))]
                    paired = partners[0]
                else:
                    before = next_partners[-1]
                    order, dropped, reused = _exchange(
                        raw[rank], before, lifts[rank],
                        not terminal and (lifts[rank + 1] > 0 or rank == size.m - 2),
                        active, terminal)
                    next_partners[-1] = [v for v in before if v not in reused] + dropped
                    paired = _align(order, partners[rank], active, other)
                next_partners.append(order)
                next_raw.append(paired)
                for c, (a, b) in enumerate(zip(order, paired, strict=True)):
                    if a not in active and b not in other:
                        raise ArithmeticError("uncovered pass")
                    source, target = (b, a) if ascending else (a, b)
                    if rank or c:
                        yield source, target
                    # At the low boundary, one extra probe materializes
                    # the right endpoint of the mandatory retry.
                    if (rank or c or sweep) and c < size.r - 1 and not (ascending and terminal):
                        yield size.dummy, target
            raw, partners = next_raw[::-1], next_partners[::-1]
            partners[0] = [partners[0][-1], *partners[0][:-1]]

    def tail(self):
        for source in chain(sorted(self.anchors[0]), [self.size.dummy]):
            yield source, self._fresh(2, source)

    def rows(self):
        return chain(self.setup(), self.passes(), self.tail())
