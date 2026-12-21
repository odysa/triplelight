"""Replay two earlier panels and two new sign distributions under the same ordinal protocol."""
from itertools import accumulate

from . import mask_locations as locations

DIRECTORY = locations.DIRECTORY.parent / "sign-groups"
REVISION = "7e78d975d01a1de028ce0aa3955cc364ba2afb90"
POLICIES = dict(certified="minority-certified4", interleave="minority-mask-interleave4",
                groups="minority-mask-groups4")


def distribution(m):
    """Hidden labels of the incumbent sign in each complete group."""
    if m == 24:
        # No incumbent positives in the first or last word.
        return (0,)+(17,)*20+(16, 16, 0)
    if m == 28:
        # Switch the incumbent to negatives. The old order must break
        # its pending-count tie strictly in favor of the negative side.
        return (16,)*13+(15,)*15
    if m in (4, 32):
        return (16,)*(m//2)+(15,)*(m//2)
    raise ValueError("unknown sign distribution")


def parameters(m):
    count = distribution(m)
    p, d = sum(count), 32*m
    q = 30*m-p
    excess = 4*(d-2*p)//3+1
    n = d+excess
    low = d+2*((n+31)//32)+4*p
    credit = 114*low//565-4*m-q
    if (p < q+m) != (m == 28) or p > q+m or not 0 <= credit < p-q-count.count(0):
        raise ValueError("incumbent or binding charge changed")
    return count, p, q, excess, credit


def signed(m, i):
    count, _, _, excess, _ = parameters(m)
    if not 0 <= i < 32*m or i % 32 in (0, 31):
        raise ValueError("choose an interior label")
    values = []
    for c in count:
        if m == 28:
            block = [1]+[-1, 1]*15+[1]
            if c == 16:
                block[2] = -1
        else:
            block = [-1]+[1]*c+[-1]*(31-c)
        values.extend(block)
    values[i] *= 1+excess
    return values


def ranks(m, i):
    """Predict exact reads by ranks, without invoking the stopping rule."""
    count, p, q, excess, s = parameters(m)
    b, j = divmod(i, 32)
    before = sum(count[:b])
    if m == 28:
        incumbent = j % 2 == 1 or (count[b] == 16 and j == 2)
        offset = (j+1)//2 + int(count[b] == 16 and j >= 2)
    else:
        incumbent = j <= count[b]
        offset = min(j, count[b])
    rank = before+offset
    y = 30*b+j-rank
    # Old scan stops immediately on the final positive, even when a
    # trailing group contains only mandatory labels.
    last = max(g for g, n in enumerate(count, 1) if n)
    old = [rank, b+1] if incumbent else [p, last]

    def shared(k):
        if not incumbent:
            return [y+min(k, before+count[b]), b+1]
        if rank <= k:
            return [rank+30*b-before, b+1]
        return [q+k, m]

    full = max((end for end in accumulate(count) if end <= s), default=0)
    d, n = 32*m, 32*m+excess
    positive = incumbent != (m == 28)
    yes = (p if m != 28 else d-p) + excess*int(positive)
    marked = d-p if incumbent else p
    metrics = [n, d, yes, positive, marked, marked, d, marked, m, d, n-yes, yes, 0]
    return metrics, [old, shared(s), shared(full)]


PANEL = locations.Panel(DIRECTORY, REVISION, POLICIES, (4, 32, 24, 28), signed, ranks)


if __name__ == "__main__":
    locations.main(PANEL)
