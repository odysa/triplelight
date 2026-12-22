"""Certify integer charge ranges from monotone required costs under increasing contention."""
from collections import deque

from audit_pack import require


RULES = ("whole", "partial")
GOALS = ("neutral", "strict")
BOUNDS = ("possible", "guaranteed")
CAP = 512


def needed(row, bound, rule, goal, stop):
    amount = row[bound][rule][goal]
    return stop+1 if amount is None else amount


def classify(left, right, low, high, rule, goal, stop):
    """A qualification must hold at every integer in the returned range."""
    a, b = [needed(left, bound, rule, goal, stop) for bound in BOUNDS]
    c, d = [needed(right, bound, rule, goal, stop) for bound in BOUNDS]
    require(0 <= a <= c <= d and a <= b <= d, "cost nonmonotonicity")
    if d <= low:
        return "guaranteed"
    if a > high:
        return "excluded"
    if b > high and c <= low:
        return "ambiguous"
    return None


def ranges(stop, initial, lookup, cap=CAP):
    points = {x: lookup(x) for x in sorted(set(initial) | {0, stop})}
    require(len(points) <= cap and 0 <= min(points) <= max(points) <= stop, "quota grid")
    labels = [(r, g) for r in RULES for g in GOALS]
    result = {r+"_"+g: [] for r, g in labels}
    queue = deque([(0, stop, labels)])
    while queue:
        low, high, work = queue.popleft()
        for x in (low, high):
            if x not in points and len(points) < cap:
                points[x] = lookup(x)
        split = []
        for rule, goal in work:
            status = "censored"
            if low in points and high in points:
                status = classify(points[low], points[high], low, high, rule, goal, stop)
            if status is None:
                split.append((rule, goal))
            else:
                result[rule+"_"+goal].append((low, high, status))
        if split:
            require(low < high, "unresolved singleton")
            mid = (low+high)//2
            queue.append((low, mid, split))
            queue.append((mid+1, high, split))
    for name, sections in result.items():
        merged = []
        for a, b, status in sorted(sections):
            require(a == (merged[-1][1]+1 if merged else 0), "search gap")
            if merged and merged[-1][2] == status:
                merged[-1][1] = b
            else:
                merged.append([a, b, status])
        require(merged[-1][1] == stop, "truncated interval")
        result[name] = merged
    # The check covers sampled interior points even if an endpoint proof sufficed.
    for rule, goal in labels:
        for key in BOUNDS:
            values = [needed(points[x], key, rule, goal, stop) for x in sorted(points)]
            require(values == sorted(values), "sampled threshold went backwards")
    return result, sorted(points)
