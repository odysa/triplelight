"""Fixed-call positional read plans with one reusable temporary allocation."""
from bisect import bisect_right
from pathlib import Path
import sys
from typing import NamedTuple

_search = sys.path.copy()
try:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "wdbench"))
    from aligned_groups import Counts, select
    from audit_pack import require
finally:
    sys.path[:] = _search


class Choice(NamedTuple):
    peak: int
    descriptors: int
    calls: int
    table: int
    temporary: int
    align: str


class Read(NamedTuple):
    temporary: int
    table: int
    slices: int


def actual(axis, window, lo, hi):
    _, a, b, _ = window
    span = axis[hi] - axis[lo]
    kept = max(0, axis[min(b, hi)] - axis[max(a, lo)])
    crossings = (lo < a < hi) + (lo < b < hi)
    views = crossings + int(bool(crossings))
    return Read(span - kept, views * 16, views)


class Source:
    """Restrict jumps by file length, total temporary bytes, and crossing count."""
    def __init__(self, axis, window, cap):
        self.axis = axis
        self.window = window
        i, a, b, j = window
        require(0 <= i <= a < b <= j < len(axis), "unknown cuts")
        require(all(0 < axis[n+1] - axis[n] <= cap for n in range(i, j)), "frame above cap")
        self.cap = min(cap, axis[j] - axis[i])
        self.jumps = 0

    def jump(self, first, stop, temporary, table):
        self.jumps += 1
        _, a, b, _ = self.window
        x = self.axis
        bound = x[first] + self.cap
        if first >= b:
            bound = min(bound, x[first] + temporary)
        else:
            left = max(0, x[a] - x[first])
            if left > temporary:
                bound = min(bound, x[first] + temporary)
            else:
                bound = min(bound, x[b] + temporary - left)
            if table == 0:
                stop = min(stop, a if first < a else b)
            elif table == 32 and first < a:
                stop = min(stop, b)
        return bisect_right(x, bound, first + 1, stop + 1) - 1

    def price(self, temporary, table, calls, descriptors):
        i, a, b, j = self.window
        numbers = []
        for at, stop in ((i, a), (a, b), (b, j), (i, b), (a, j), (i, j)):
            n = 0
            while at < stop:
                end = self.jump(at, stop, temporary, table)
                if end == at:
                    return None
                at = end
                n += 1
                if n > calls:
                    return None
            numbers.append(n)
        selected = select(Counts(*numbers), calls)
        if selected.descriptors > descriptors:
            return None
        return Choice(temporary + table, selected.descriptors, selected.calls,
                      table, temporary, selected.align)

    def solve(self, calls, descriptors=4):
        choices = []
        for table in (0, 32, 48):
            lo, hi = 0, self.cap
            option = self.price(hi, table, calls, descriptors)
            if option is None:
                continue
            while lo < hi:
                mid = (lo + hi) // 2
                candidate = self.price(mid, table, calls, descriptors)
                if candidate is None:
                    lo = mid + 1
                else:
                    hi = mid
                    option = candidate
            choices.append(option)
        require(choices, "infeasible submission limit")
        return min(choices)

    def groups(self, plan):
        i, a, b, j = self.window
        boundaries = {"none": (i, j), "left": (i, a, j), "right": (i, b, j), "both": (i, a, b, j)}
        for first, stop in zip(boundaries[plan.align], boundaries[plan.align][1:]):
            while first < stop:
                end = self.jump(first, stop, plan.temporary, plan.table)
                require(end > first, "unrealizable opening")
                yield first, end
                first = end


class Replay(NamedTuple):
    fixed: int
    shrink: int
    exact: int
    calls: int
    jumps: int


def replay(axis, demand, held, cap):
    i, j = demand
    a, b = held
    require(0 <= i < j < len(axis) and 0 <= a < b < len(axis), "invalid replay")
    spans = ((i, min(j, a)), (max(i, b), j))
    probes = 0

    def evaluate(allowance):
        nonlocal probes
        calls = largest = 0
        for first, stop in spans:
            while first < stop:
                probes += 1
                end = bisect_right(axis, axis[first] + allowance, first+1, stop+1) - 1
                if end == first:
                    return None
                calls += 1
                largest = max(largest, axis[end] - axis[first])
                first = end
        return calls, largest

    fixed = min(axis[j] - axis[i], cap)
    trial = evaluate(fixed)
    require(trial is not None, "frame above replay cap")
    calls, shrink = trial
    lo, hi = 0, shrink
    while lo < hi:
        mid = (lo + hi) // 2
        point = evaluate(mid)
        if point is None or point[0] > calls:
            lo = mid + 1
        else:
            hi = mid
    return Replay(fixed, shrink, lo, calls, probes)
