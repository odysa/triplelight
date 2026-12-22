"""Tight worst-case overlap cost for one unknown monotone demand prefix at a fixed width."""

from collections import deque
from fractions import Fraction
import json

from .role_costs import require
from .role_front import header
from .role_guard_cases import packet, write
from .role_implicit_width import slots


def instance(n, stop):
    """The first stop-1 pivots reveal identical local histories at every longer stop."""
    require(1 <= stop <= n <= 128, "invalid active horizon")
    w, s = 3*n+2, 3*n+3
    rows = [(s, 0, i) for i in range(1, n+1) if i != stop] + [(s, 0, w), (w, 0, stop)]
    rows += [(u, 0, stop) for u in range(n+1, 3*n+2)]
    rows += [(x, 1, x) for x in range(1, s+1)]
    rows.sort()
    return rows, packet(rows, [[s, 1]], [[i, 1] for i in range(1, n+1)])


def comparator(n):
    """Peak over reserve cuts including both map arrays in flight and one persistent row."""
    require(1 <= n <= 128, "unsupported header width")
    pair = header(n)+24
    first = slots(1)*pair+336
    pressure = [0]
    for p in range(1, n+1):
        current, last = slots(p), slots(p-1)
        resident = current + (last if current > last else 0)
        pressure.append(max(pressure[-1], first + resident*pair + p*336))
    return pressure


def price(n, path):
    control = comparator(n)
    B = 336+header(n)
    require(path[-1] == n, "uncovered horizon")
    first, ratio = 0, Fraction(0)
    history = []
    for size in path:
        require(first < size <= n, "nonmonotone capacity")
        value = Fraction(B*(1+first+size), control[first+1])
        history.append(value)
        ratio = max(ratio, value)
        first = size
    return dict(ratio=str(ratio), copies=sum(path[:-1]), bytes=B*sum(path[:-1]),
                path=path, tight=[a+1 for a, v in zip([0]+path[:-1], history, strict=True) if v == ratio])


def envelope(control, unit):
    """Evaluate min_j unit*(x+j)/control[j] on 1<=j<=x in linear arithmetic work."""
    def crossing(a, b):
        return Fraction(b*control[a]-a*control[b], control[b]-control[a])

    lines = deque()
    for p in range(1, len(control)):
        if not lines or control[lines[-1]] < control[p]:
            while len(lines) >= 2 and crossing(lines[-2], lines[-1]) >= crossing(lines[-1], p):
                lines.pop()
            lines.append(p)
        while len(lines) >= 2 and crossing(lines[0], lines[1]) <= p:
            lines.popleft()
        yield Fraction(unit*(p+lines[0]), control[lines[0]])


def best(n):
    """Lower bound by crossing each target. Reconstruct at the bound with fewest copied slots."""
    control = comparator(n)
    B = 336+header(n)
    lower = list(envelope(control, B))
    limit = max(lower)
    chosen = minimum_copy(n, limit)
    require(chosen is not None and Fraction(chosen["ratio"]) == limit, "missed lower envelope")
    chosen["cut"] = lower.index(limit)+1
    return chosen


def minimum_copy(n, limit):
    control = comparator(n)
    B = 336+header(n)
    previous, next_needed = [], 1
    for first in range(1, n+1):
        if first > next_needed:
            break
        high = min(n, int(limit*control[first]/B)-first)
        while next_needed <= high:
            previous.append(first-1)
            next_needed += 1
    if len(previous) != n:
        return None
    reverse = [n]
    while previous[reverse[-1]-1]:
        reverse.append(previous[reverse[-1]-1])
    return price(n, reverse[::-1])


def limited(n, copies):
    """A final interval narrower than the minimum gap identifies the exact ratio."""
    require(copies >= 0, "negative transfer limit")
    control = comparator(n)
    result = price(n, [n])
    low, high = Fraction(0), Fraction(result["ratio"])
    while (high-low)*control[n]**2 >= 1:
        test = (low+high)/2
        candidate = minimum_copy(n, test)
        if candidate and candidate["copies"] <= copies:
            result, high = candidate, test
        else:
            low = test
    return result


def clip(n):
    path = [1]
    while path[-1] < n:
        path.append(min(n, 2*path[-1]))
    return price(n, path)


def table():
    return {n: dict(best=best(n), doubling=clip(n), capped=limited(n, clip(n)["copies"]))
            for n in (7, 16, 32, 64, 128)}


def save(root, n, stop):
    rows, data = instance(n, stop)
    root.mkdir()
    write(rows, root/"rows.bin")
    (root/"packet.json").write_text(json.dumps(data, indent=2, sort_keys=True)+"\n")


if __name__ == "__main__":
    print(json.dumps(table(), indent=2))
