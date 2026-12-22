"""Independent at-most-cost reachability on local widths, including one-byte lower bounds."""
from bisect import bisect_right

from pressure import actual, require


def frontier(axis, window, cap, calls, bound, table=None):
    """Minimum attainable call count at every descriptor allowance up to four."""
    i, _, _, j = window
    at = [i] * 5
    first = [calls + 1] * 5

    def advance(start, allowance):
        if start == j:
            return j
        left = start
        right = bisect_right(axis, axis[start] + cap, start + 1, j + 1) - 1
        while left < right:
            mid = (left + right + 1) // 2
            edge = actual(axis, window, start, mid)
            debit = edge.table if table is None else table
            if edge.slices <= allowance and edge.table <= debit and edge.temporary + debit <= bound:
                left = mid
            else:
                right = mid - 1
        return left

    for n in range(1, calls + 1):
        memo = {}
        after = at.copy()
        for cost, start in enumerate(at):
            for extra in (0, 2, 3):
                if cost + extra > 4:
                    break
                key = start, extra
                if key not in memo:
                    memo[key] = advance(start, extra)
                dest = cost + extra
                after[dest] = max(after[dest], memo[key])
        for cost, end in enumerate(after):
            if end == j:
                first[cost] = min(first[cost], n)
        at = after
        if min(at) == j:
            break
    return first


def verify(axis, window, cap, budget, separate, arena):
    unrestricted = frontier(axis, window, cap, budget, cap + 48)
    desc = next(d for d, n in enumerate(unrestricted) if n <= budget)
    calls = unrestricted[desc]
    table = 48 if desc == 3 else 32 if desc else 0
    for plan, reserve in ((separate, table), (arena, None)):
        require(plan[:2] == (calls, desc), "wrong physical objective")
        best = plan.capacity
        require(best >= 0 and frontier(axis, window, cap, calls, best, reserve)[desc] == calls,
                "capacity not attained")
        require(not best or frontier(axis, window, cap, calls, best - 1, reserve)[desc] > calls,
                "lower capacity feasible")
    require(separate.capacity - table <= arena.capacity <= separate.capacity,
            "inverted arena requirement")


def replay(axis, demand, held, cap, result):
    i, j = demand
    a, b = held

    def group(q):
        calls = peak = 0
        for at, stop in ((i, min(a, j)), (max(b, i), j)):
            while at < stop:
                end = bisect_right(axis, axis[at] + q, at + 1, stop + 1) - 1
                if at == end:
                    return None
                peak = max(peak, axis[end] - axis[at])
                calls += 1
                at = end
        return calls, peak

    require(group(cap) == result[:2] and group(result.exact) == (result.calls, result.exact),
            "changed replay controls")
    if result.exact:
        less = group(result.exact - 1)
        require(less is None or less[0] > result.calls, "smaller replay capacity feasible")
