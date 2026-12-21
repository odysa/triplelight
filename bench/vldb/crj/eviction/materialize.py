"""Realize ordered prefix decisions without eagerly buying a virtual cover."""
from bisect import bisect_left
from collections import OrderedDict
from dataclasses import dataclass

from .schedule import serve


@dataclass
class Traffic:
    events: int = 0
    backtracks: int = 0
    peak: int = 0
    probes: int = 0
    skips: int = 0
    wider_answers: int = 0
    frontier: int = 0


class _Failures:
    """Downward closure of failed cells for the current occurrence only."""

    def __init__(self, independent):
        self._cells = []
        self._independent = independent

    def known(self, x, y):
        index = bisect_left(self._cells, (x,))
        return index < len(self._cells) and self._cells[index][1] >= y

    def add(self, x, y):
        cells = self._cells
        if self._independent and cells:
            # Only direct witnesses permit combining independent axis maxima.
            a, b = cells[0]
            cells[0] = max(a, x), max(b, y)
        else:
            i = bisect_left(cells, (x,))
            j = i + (i < len(cells) and cells[i][0] == x)
            while i and cells[i - 1][1] <= y:
                i -= 1
            cells[i:j] = [(x, y)]
        return len(cells)

    def clear(self):
        self._cells.clear()


class Cache:
    """A resize and probe interface for a single hidden-certificate stream.

    The physical test must honor its length parameters even if a cursor
    retains a longer suffix. With bypass, a wider physical proof can finish
    an occurrence earlier than the virtual policy would have.
    """

    def __init__(self, capacity, test, resize, mode, *, independent=False):
        if mode not in ("defer", "retain", "bypass"):
            raise ValueError("unknown realization mode")
        self._capacity = capacity
        self._test = test
        self._resize = resize
        self._mode = mode
        self._virtual = {}
        self._kept = {}
        self._spare = OrderedDict()
        self._size = 0
        self._failed = _Failures(independent)
        self.traffic = Traffic()

    def _write(self, key, length):
        old = self._kept.get(key, 0)
        self._resize(*key, length)
        self._size += length - old
        log = self.traffic
        log.peak = max(log.peak, self._size)
        log.events += max(0, length - old)
        log.backtracks += max(0, old - length)
        if length:
            self._kept[key] = length
        else:
            del self._kept[key]

    def resize(self, side, root, length):
        key = side, root
        if length:
            self._virtual[key] = length
        else:
            del self._virtual[key]
        if self._kept.get(key, 0) <= length:
            self._spare.pop(key, None)
        elif self._mode == "defer":
            self._write(key, length)
        else:
            # Oldest expired suffix first. Only one entry per live root.
            self._spare[key] = None

    def _fetch(self, key, target):
        excess = self._size + target - self._kept.get(key, 0) - self._capacity
        while excess > 0:
            victim = next(iter(self._spare))
            start = self._virtual.get(victim, 0)
            end = self._kept[victim]
            count = min(excess, end - start)
            self._write(victim, end - count)
            if end - count == start:
                del self._spare[victim]
            excess -= count
        self._write(key, target)

    def test(self, s, t, x, y):
        left, right = (0, s), (1, t)
        log = self.traffic
        a, b = self._kept.get(left, 0), self._kept.get(right, 0)
        if self._failed.known(x, y) and (self._mode != "bypass" or (a <= x and b <= y)):
            log.skips += 1
            return None

        # Probe residents first, then materialize the cheaper side first.
        # The current physical state may change when an expired suffix pays
        # for the opposite endpoint, so reread both lengths after each fetch.
        purchases = []
        if a < x:
            purchases.append((x - a, left, x))
        if b < y:
            purchases.append((y - b, right, y))
        purchases.sort(reverse=True)
        while True:
            if self._mode != "bypass":
                a, b = min(a, x), min(b, y)
            if not self._failed.known(a, b):
                log.probes += 1
                verdict = self._test(s, t, a, b)
                if verdict is not None:
                    log.wider_answers += a > x or b > y
                    self._failed.clear()
                    return verdict
                log.frontier = max(log.frontier, self._failed.add(a, b))
            else:
                log.skips += 1
            if not purchases:
                return None
            _, key, target = purchases.pop()
            self._fetch(key, target)
            a, b = self._kept.get(left, 0), self._kept.get(right, 0)


def buffered(rows, capacity, policy, test, resize, *, mode="bypass", independent=False, scheduler=serve):
    """Execute a virtual schedule and return its stats and real traffic separately."""
    cache = Cache(capacity, test, resize, mode, independent=independent)
    answers, virtual = scheduler(rows, capacity, policy, cache.test, cache.resize)
    if cache.traffic.events > virtual.events or cache.traffic.peak > capacity:
        raise ArithmeticError("physical materialization violated virtual accounting")
    return answers, virtual, cache.traffic
