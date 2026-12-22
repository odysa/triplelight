"""Choose opaque search pivots under two pointwise comparison deadlines."""

from bisect import bisect_right
from functools import lru_cache

from .role_costs import require


@lru_cache(maxsize=256)
def depths(width):
    """One-based comparison counts for the two boundary checks and upper midpoints."""
    require(width >= 3, "a nonempty physical interior is required")
    values = [1]+[0]*(width-2)+[2]

    def midpoint(start, end, cost):
        if start < end:
            i = (start+end)//2
            values[i] = cost
            midpoint(start, i, cost+1)
            midpoint(i+1, end, cost+1)

    midpoint(1, width-1, 3)
    return tuple(values)


def contracts(n, m, fixed):
    require(3 <= m <= n, "inconsistent spans")
    dynamic, finger = depths(n)[-m:], depths(m)
    if fixed:
        return tuple(v-2 for v in dynamic[1:-1]), tuple(v-2 for v in finger[1:-1])
    return dynamic, finger


def coordinates(deadlines):
    """Earliest strictly increasing dyadics on a common integer grid."""
    exponent = max(deadlines)
    current = 0
    result = []
    for d in deadlines:
        shift = exponent-d
        current = ((current >> shift)+1) << shift
        result.append(current)
    return result, 1 << exponent


def excess(deadlines):
    at, size = coordinates(deadlines)
    return max(0, at[-1].bit_length()-size.bit_length()+1)


def caps(a, b, slack):
    return [min(d, f+slack) for d, f in zip(a, b, strict=True)]


def no_loss(a, b):
    """Smallest additive allowance over b while preserving every depth in a."""
    low, high = -1, max(0, max(x-y for x, y in zip(a, b, strict=True)))
    while low+1 < high:
        mid = (low+high)//2
        if excess(caps(a, b, mid)):
            low = mid
        else:
            high = mid
    return high


def tree(deadlines):
    """A preorder array. Each pivot stores the size of its left subtree."""
    positions, width = coordinates(deadlines)
    require(positions[-1] < width, "deadlines infeasible")
    values = bytearray()

    def arrange(i, j, left, right):
        if i == j:
            return
        center = (left+right)//2
        root = max(i, bisect_right(positions, center, i, j)-1)
        values.append(root-i)
        arrange(i, root, left, center)
        arrange(root+1, j, center, right)

    arrange(0, len(positions), 0, width)
    return bytes(values)


def extract(plan):
    """Comparison count for every key in sorted order."""
    out = [0]*len(plan)

    def visit(i, j, pos, depth):
        if i == j:
            return
        root = i+plan[pos]
        require(root < j, "pivot outside the interval")
        out[root] = depth
        visit(i, root, pos+1, depth+1)
        visit(root+1, j, pos+1+root-i, depth+1)

    visit(0, len(plan), 0, 1)
    return out


def clipped(n, m):
    """Literal costs on the common suffix under free pruning of the Dynamic tree."""
    require(3 <= m <= n, "inconsistent spans")
    offset = n-m
    values = [1]+[0]*(m-2)+[2]

    def prune(i, j, depth):
        if i < j:
            middle = (i+j)//2
            if middle <= offset:
                prune(middle+1, j, depth)
            else:
                values[middle-offset] = depth
                prune(i, middle, depth+1)
                prune(middle+1, j, depth+1)

    prune(1, n-1, 3)
    return values


def ceiling(width, fixed):
    """Exact worst minimum regret among all spans through this width."""
    if width < 5:
        return 0
    k = (width-1).bit_length()-1
    return (k-1).bit_length() if fixed else (k+2).bit_length()-2


def tight(k, beta, r, fixed):
    """Exact feasibility on the complete one-rank-shift family."""
    require(k >= 2 and r >= beta >= 0, "nonnegative slack and full height")
    period = 1+r-beta
    if fixed:
        return (k-1)//period < 1 << beta
    return (k+1)//period <= (1 << (beta+2))-2


def choose(n, m, fixed, preserve):
    dynamic, finger = contracts(n, m, fixed)
    if preserve:
        cost = no_loss(dynamic, finger)
        limits = caps(dynamic, finger, cost)
    else:
        base = caps(dynamic, finger, 0)
        cost = excess(base)
        limits = [k+cost for k in base]
    plan = tree(limits)
    actual = extract(plan)
    require(all(v <= d for v, d in zip(actual, limits, strict=True)), "late pivot")
    return cost, plan
