"""Necessary displacement at every primary cut count, before paying for any donor."""
from array import array
from bisect import bisect_right

from stream_certificate import require


LONGEST = 160000
TRANSITIONS = 240000000


def thresholds(widths, cap, count, saving):
    """Price one more lost primary group at a time with two candidate final cuts per prefix."""
    n = len(widths)
    require(0 < n <= LONGEST and 0 <= saving < count, "unsupported primary profile")
    volume = array("I", [0])
    groups = array("I", [0])
    first = array("I", [0])
    cut = 0
    for width in widths:
        require(0 < width <= min(cap, 6171), "unsupported primary frame")
        total = volume[-1]+width
        while total-volume[cut] > cap:
            cut += 1
        volume.append(total)
        groups.append(groups[cut]+1)
        first.append(cut)
    require(groups[-1] == count and volume.itemsize == 4, "primary profile mismatch")

    prior = array("I", [0])*(n+1)
    results = [(0, 0)]
    for deficit in range(1, saving+1):
        # current[i] prices the overflow at groups[i]-deficit remaining calls.
        current = array("I", [0])*(n+1)
        for i in range(bisect_right(groups, deficit), n+1):
            if groups[i] == deficit+1:
                current[i] = volume[i]-cap
            else:
                j = first[i]
                left = current if groups[j-1] == groups[j] else prior
                excess = volume[i]-volume[j-1]-cap
                current[i] = min(current[j], left[j-1]+excess)
        pooled = max(0, volume[-1]-(count-deficit)*cap)
        require(current[-1] >= pooled and current[-1] > results[-1][1],
                "nonmonotone pressure")
        results.append((pooled, current[-1]))
        prior = current
    return results
