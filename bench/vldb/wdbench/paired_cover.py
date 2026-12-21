"""Price a directory-only cover of one POS posting via the opposite native OSP order."""
from array import array
from dataclasses import dataclass

from audit_pack import require
from paired_route import CAP, Cost

MAX_ID = (1 << 64) - 1


def threshold(fence, key, role):
    """Greatest subject s with its hypothetical row <= the stored lexicographic fence."""
    p, o = key
    a, b, c = fence
    if role == 0:
        if (a, b) == (p, o):
            return c
        return MAX_ID if (a, b) > (p, o) else 0
    if a == o:
        return b - int(c < p)
    return MAX_ID if a > o else 0


def column(offsets, first, fences, key, role):
    """The previous fence gives the exclusive lower bound. Repeated highs denote empty slices."""
    predecessor = next(fences, None)
    require(role in (0, 1) and predecessor is not None and threshold(predecessor, key, role) == 0,
            "missing lower fence")
    return [(threshold(f, key, role), offsets[i + 1] - offsets[i]) for i, f in enumerate(fences, first)]


def coverage(columns):
    """Stream native pairs whose subject intervals intersect, retaining even one-ID overlaps."""
    at = [0, 0]
    low = 0
    while at[0] < len(columns[0]) and at[1] < len(columns[1]):
        end = min(columns[r][at[r]][0] for r in (0, 1))
        if end > low:
            yield tuple(at)
        require(end >= low, "decreasing subject fence")
        low = end
        for r in (0, 1):
            if columns[r][at[r]][0] == end:
                at[r] += 1


@dataclass
class Cover:
    charge: int
    chosen: tuple

    def physical(self, columns, cap=CAP):
        """Execute the chosen masks with the fewest unsplit contiguous reads."""
        payload = calls = 0
        for column, chosen in zip(columns, self.chosen, strict=True):
            occupied = 0
            for (_, width), buy in zip(column, chosen, strict=True):
                require(0 < width <= cap, "unreadable frame")
                if buy:
                    payload += width
                    if not occupied or occupied + width > cap:
                        calls += 1
                        occupied = 0
                    occupied += width
                else:
                    occupied = 0
        return Cost(payload, calls)


def optimum(columns, call, stripe=None):
    """Four live purchase states, one byte per transition to reconstruct the chosen masks."""
    inf = 1 + sum(width + call for column in columns for _, width in column)
    costs = [0, inf, inf, inf]
    history = bytearray()
    at = [-1, -1]
    occupied = [0, 0]

    def advance(r):
        at[r] += 1
        width = columns[r][at[r]][1]
        require(0 < width and (stripe is None or width <= stripe), "invalid extent width")
        crossing = stripe is not None and occupied[r] + width > stripe
        occupied[r] = width if crossing else occupied[r] + width
        bit = 1 << r
        previous = r << 4
        for off in (0, 3 ^ bit):
            on = off | bit
            skip, buy = costs[off], costs[on]
            if buy < skip:
                costs[off] = buy
                previous |= 1 << off
            if buy + (call if crossing else 0) <= skip + call:
                costs[on] = buy + (call if crossing else 0) + width
                previous |= 1 << on
            else:
                costs[on] = skip + call + width
        history.append(previous)

    masks = tuple(bytearray(len(column)) for column in columns)
    for r, _, needed in steps(columns):
        advance(r)
        if needed:
            costs[0] = inf

    state = min(range(4), key=costs.__getitem__)
    charge = costs[state]
    for previous in reversed(history):
        r = previous >> 4
        bit = 1 << r
        masks[r][at[r]] = int(bool(state & bit))
        at[r] -= 1
        state = (state & ~bit) | (((previous >> state) & 1) << r)
    require(state == 0 and charge < inf, "no feasible directory cover")
    return Cover(charge, masks)


def steps(columns):
    """Choose one new frame at a time, then enforce any newly exposed edge."""
    if not all(columns):
        return
    yield 0, 0, False
    at = [0, 0]
    low, role = 0, 1
    while at[0] < len(columns[0]) and at[1] < len(columns[1]):
        left, right = columns[0][at[0]][0], columns[1][at[1]][0]
        end = min(left, right)
        require(end >= low, "decreasing subject fence")
        yield role, at[role], end > low
        low = end
        role = int(right < left)
        at[role] += 1


def dominates(x, y, extra, call):
    """A purchased frame can stand in for a skip. Each fuller active call costs at most one restart."""
    a, b = x
    u, v = y
    return ((a > 0 or not u) and (b > 0 or not v)
            and call * ((a > u > 0) + (b > v > 0)) <= extra)


def bounded(columns, call, cap=CAP):
    """Prune dominated call occupancies and retain a compact traceback."""
    require(call >= 0 and cap > 0, "invalid native call policy")
    frontier = [((0, 0), 0)]
    offsets, history = array("I"), array("H")
    widest = 1
    counts = [0, 0]
    for role, i, needed in steps(columns):
        width = columns[role][i][1]
        require(0 < width <= cap, "invalid frame width")
        counts[role] += 1
        choices = {}
        for parent, (state, cost) in enumerate(frontier):
            before, other = state[role], state[1 - role]
            if not needed or other:
                skipped = (other, 0) if role else (0, other)
                if skipped not in choices or choices[skipped][0] > cost:
                    choices[skipped] = (cost, parent)
            start = not before or before + width > cap
            size = width if start else before + width
            paid = (other, size) if role else (size, other)
            total = cost + width + call * start
            if paid not in choices or choices[paid][0] > total:
                choices[paid] = (total, parent)

        offsets.append(len(history))
        frontier = []
        for state, (price, parent) in sorted(choices.items(), key=lambda p: p[1][0]):
            if any(dominates(t, state, price - v, call) for t, v in frontier):
                continue
            frontier.append((state, price))
            history.append((parent << 2) | (role << 1) | int(bool(state[role])))
        widest = max(widest, len(frontier))
        require(widest <= 1 << 14, "traceback frontier exceeded")

    masks = tuple(bytearray(len(column)) for column in columns)
    target = 0
    for offset in reversed(offsets):
        code = history[offset + target]
        role = (code >> 1) & 1
        counts[role] -= 1
        masks[role][counts[role]] = code & 1
        target = code >> 2
    require(target == 0 and counts == [0, 0], "incomplete traceback")
    return Cover(frontier[0][1], masks), widest, len(history)
