"""Independent coverage DP at each descriptor budget. No scalar-count formula in this solver."""
from bisect import bisect_right

from audit_pack import require


def reach(axis,window,cap):
    """Fewest calls at each allowance 0..4 using only start and end zones."""
    start,_,_,stop = window
    regions = [(a,b) for a,b in zip(window,window[1:]) if a<b]
    levels = [start]*5
    result = [None]*5
    for step in range(1,stop-start+1):
        previous = levels
        levels = previous.copy()
        jumps = {}
        for rank,(a,b) in enumerate(regions):
            for d,ready in enumerate(previous):
                if ready < a or ready >= stop:
                    continue
                # Shorten a feasible prefix to this precise start.
                # Any earlier start in this region cannot end later.
                first = min(ready,b-1)
                if first not in jumps:
                    jumps[first] = bisect_right(axis,axis[first]+cap,first+1,stop+1)-1
                for k,(l,r) in enumerate(regions[rank:]):
                    price = d+(k+1 if k else 0)
                    if price >= len(levels):
                        break
                    last = min(jumps[first],r)
                    if last > max(first,l):
                        levels[price] = max(levels[price],last)
        require(levels[0]>previous[0] and levels==sorted(levels),"infeasible reach")
        for d,end in enumerate(levels):
            if end == stop and result[d] is None:
                result[d] = step
        if levels[0] == stop:
            return result
    raise ValueError("uncovered frame")


def verify(axis,window,cap,groups):
    """Count actual region slices touched by every group of a proposed plan."""
    cursor = window[0]
    calls = descriptors = 0
    for start,stop in groups:
        require(cursor == start < stop <= window[-1] and 0 < axis[stop]-axis[start] <= cap,
                "gap, overlap or oversized group")
        views = sum(max(a,start)<min(b,stop) for a,b in zip(window,window[1:]))
        require(1<=views<=3, "missing destination")
        descriptors += views if views>1 else 0
        calls += 1
        cursor = stop
    require(cursor == window[-1],"uncovered suffix")
    return calls,descriptors
